"""Automação local de pastas e aplicativos com prévia e confirmação explícita."""
from __future__ import annotations

import os
import platform
import re
import shlex
import shutil
import subprocess
import threading
import time
from pathlib import Path

_SISTEMA = platform.system()
_OCULTAR = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if _SISTEMA == "Windows" else {}
_CATEGORIAS_PT = {
    "Images": "Imagens", "Videos": "Vídeos", "Audio": "Áudio",
    "Documents": "Documentos", "Archives": "Compactados",
    "Installers": "Instaladores", "Code": "Código", "Other": "Outros",
}
_PLANOS_PENDENTES: dict[str, tuple[float, tuple]] = {}
_TRAVA_PLANOS = threading.RLock()
_VALIDADE_PLANO = 300


def _registrar(player, mensagem: str) -> None:
    if player is not None and hasattr(player, "write_log"):
        try:
            player.write_log("SYS: " + mensagem)
        except Exception:
            pass


def _resolver_pasta(caminho: str) -> Path:
    from actions.file_tools import _folder
    valor = (caminho or "").strip()
    if valor.casefold() in {"esta pasta", "essa pasta", "pasta atual", "this folder", "current folder"}:
        valor = "Downloads"
    return _folder({"path": valor}, "Downloads")


def _coletar_plano(pasta: Path) -> tuple:
    from actions.file_tools import CATS

    agora = time.time()
    plano = []
    for arquivo in sorted(pasta.iterdir(), key=lambda item: item.name.casefold()):
        if arquivo.name.startswith(".") or arquivo.is_symlink() or not arquivo.is_file():
            continue
        estado = arquivo.stat()
        if agora - estado.st_mtime < 600:
            continue
        extensao = arquivo.suffix.lower()
        categoria = next((nome for nome, extensoes in CATS.items() if extensao in extensoes), "Other")
        plano.append((arquivo, categoria, estado.st_mtime_ns, estado.st_size))
    return tuple(plano)


def _resumo(plano: tuple) -> str:
    contagens: dict[str, int] = {}
    for _, categoria, _, _ in plano:
        contagens[categoria] = contagens.get(categoria, 0) + 1
    return " · ".join(
        f"{_CATEGORIAS_PT.get(categoria, categoria)}: {quantidade}"
        for categoria, quantidade in sorted(contagens.items(), key=lambda item: (-item[1], item[0]))
    )


def _formatar_previa(pasta: Path, plano: tuple) -> str:
    unidade = "arquivo" if len(plano) == 1 else "arquivos"
    linhas = [f"Prévia de organização — {pasta.name} ({len(plano)} {unidade}): {_resumo(plano)}."]
    linhas.append("Arquivos recentes e subpastas serão mantidos no lugar.")
    for arquivo, categoria, _, _ in plano[:30]:
        linhas.append(f"• {arquivo.name} → {_CATEGORIAS_PT.get(categoria, categoria)}/")
    if len(plano) > 30:
        linhas.append(f"• e mais {len(plano) - 30} arquivos.")
    linhas.append("Diga “confirmar organização” para mover exatamente estes arquivos.")
    return "\n".join(linhas)


def _registrar_desfazer(movidos: tuple) -> None:
    from core.undo import push_undo

    def desfazer() -> str:
        restaurados = 0
        pendentes = []
        for destino, origem in reversed(movidos):
            try:
                if not destino.exists():
                    continue
                if origem.exists():
                    pendentes.append(origem.name)
                    continue
                origem.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(destino), str(origem))
                restaurados += 1
            except OSError:
                pendentes.append(origem.name)
        mensagem = f"Restaurei {restaurados} arquivos."
        if pendentes:
            mensagem += " Alguns arquivos não puderam voltar porque o destino já está ocupado."
        return mensagem

    push_undo(f"organização da pasta ({len(movidos)} arquivos)", desfazer)


def _organizar_pasta(caminho: str, confirmado: bool, player=None) -> str:
    pasta = _resolver_pasta(caminho)
    try:
        pasta = pasta.resolve(strict=True)
    except OSError:
        return f"Não encontrei a pasta {pasta}."
    if not pasta.is_dir():
        return f"O caminho informado não é uma pasta: {pasta}."

    chave = str(pasta)
    if not confirmado:
        try:
            plano = _coletar_plano(pasta)
        except OSError as erro:
            return f"Não consegui analisar {pasta}: {erro}"
        if not plano:
            with _TRAVA_PLANOS:
                _PLANOS_PENDENTES.pop(chave, None)
            return f"Não há arquivos antigos para organizar em {pasta}."
        with _TRAVA_PLANOS:
            _PLANOS_PENDENTES[chave] = (time.monotonic() + _VALIDADE_PLANO, plano)
        previa = _formatar_previa(pasta, plano)
        _registrar(player, f"Prévia pronta para {pasta.name}: {len(plano)} arquivos.")
        _registrar(player, previa.splitlines()[0])
        return previa

    with _TRAVA_PLANOS:
        registro = _PLANOS_PENDENTES.pop(chave, None)
    if registro is None or registro[0] < time.monotonic():
        return "Não há uma prévia válida para essa pasta. Peça uma prévia antes de confirmar."
    plano = registro[1]

    for arquivo, _, mtime_ns, tamanho in plano:
        try:
            estado = arquivo.stat(follow_symlinks=False)
            if (arquivo.is_symlink() or not arquivo.is_file()
                    or estado.st_mtime_ns != mtime_ns or estado.st_size != tamanho):
                return f"{arquivo.name} mudou desde a prévia. Peça outra prévia antes de organizar."
        except OSError:
            return f"{arquivo.name} não está mais disponível. Peça outra prévia antes de organizar."

    movidos = []
    try:
        for arquivo, categoria, _, _ in plano:
            destino_pasta = pasta / _CATEGORIAS_PT.get(categoria, categoria)
            destino_pasta.mkdir(exist_ok=True)
            destino = destino_pasta / arquivo.name
            indice = 1
            while destino.exists():
                destino = destino_pasta / f"{arquivo.stem} ({indice}){arquivo.suffix}"
                indice += 1
            shutil.move(str(arquivo), str(destino))
            movidos.append((destino, arquivo))
        if movidos:
            _registrar_desfazer(tuple(movidos))
    except Exception as erro:
        for destino, origem in reversed(movidos):
            try:
                if destino.exists() and not origem.exists():
                    shutil.move(str(destino), str(origem))
            except OSError:
                pass
        return f"A organização foi interrompida e revertida: {erro}"

    unidade = "arquivo" if len(movidos) == 1 else "arquivos"
    mensagem = f"Organizei {len(movidos)} {unidade} em {pasta} — {_resumo(plano)}."
    if movidos:
        mensagem += " Diga “desfazer” para restaurar os locais anteriores."
    _registrar(player, mensagem)
    return mensagem


def _nome_do_aplicativo(nome: str) -> tuple[str, bool]:
    chave = nome.strip().casefold()
    apelido = {
        "explorador de arquivos": "explorer",
        "gerenciador de arquivos": "explorer",
        "navegador": "chrome",
        "editor de código": "code",
    }.get(chave, chave)
    try:
        from actions.open_app import _APP_ALIASES
        mapa = _APP_ALIASES.get(apelido)
        if mapa:
            return mapa.get(_SISTEMA, nome.strip()), True
    except Exception:
        pass
    return apelido if chave in {"explorador de arquivos", "gerenciador de arquivos", "navegador", "editor de código"} else nome.strip(), False


def _abrir_aplicativo(nome: str) -> bool:
    alvo, conhecido = _nome_do_aplicativo(nome)
    if not alvo or len(alvo) > 160 or any(ord(caractere) < 32 for caractere in alvo):
        return False
    try:
        if _SISTEMA == "Windows":
            if alvo.lower().startswith(("shell:", "ms-settings:")):
                os.startfile(alvo)  # type: ignore[attr-defined]
                return True
            executavel = shutil.which(alvo)
            if executavel:
                subprocess.Popen([executavel], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **_OCULTAR)
                return True
            if not re.fullmatch(r"[A-Za-z0-9 _.-]{1,100}", alvo):
                return False
            os.startfile(alvo)  # type: ignore[attr-defined]
            return True

        if _SISTEMA == "Darwin":
            resultado = subprocess.run(["open", "-a", alvo], capture_output=True, timeout=10)
            return resultado.returncode == 0

        partes = shlex.split(alvo) if conhecido else [alvo]
        if not partes or not re.fullmatch(r"[A-Za-z0-9_.+-]+", partes[0]):
            return False
        executavel = shutil.which(partes[0])
        if executavel:
            subprocess.Popen([executavel, *partes[1:]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        if shutil.which("gtk-launch"):
            identificador = partes[0].lower().replace("_", "-")
            resultado = subprocess.run(["gtk-launch", identificador], capture_output=True, timeout=8)
            return resultado.returncode == 0
    except (OSError, subprocess.SubprocessError, ValueError):
        return False
    return False


def _alternar_aplicativo(nome: str, player=None) -> str:
    nome = (nome or "").strip()
    if not nome or len(nome) > 120 or any(ord(caractere) < 32 for caractere in nome):
        return "Informe o nome do aplicativo que deseja abrir."
    if nome.casefold() in {"jarvis", "j.a.r.v.i.s"}:
        return "O JARVIS já está aberto nesta janela."

    _registrar(player, f"Trocando para {nome}.")
    try:
        from actions.app_manager import app_manager
        resposta = app_manager({"action": "focus", "name": nome})
    except Exception:
        resposta = ""

    if "Brought forward" in resposta:
        resultado = f"A janela de {nome} está em primeiro plano."
    elif _abrir_aplicativo(nome):
        resultado = f"Abri {nome}. Se já estava em execução, o sistema pode trazê-lo para frente."
    else:
        _, nome_conhecido = _nome_do_aplicativo(nome)
        alternativa = ""
        if nome_conhecido:
            try:
                from actions.open_app import open_app
                alternativa = open_app({"app_name": nome})
            except Exception:
                pass
        if alternativa.startswith("Opened "):
            resultado = f"Abri {nome} pelo menu de aplicativos."
        else:
            resultado = f"Não consegui abrir {nome}. Confira se o aplicativo está instalado."
    _registrar(player, resultado)
    return resultado


def _abrir_pasta(caminho: str, player=None) -> str:
    pasta = _resolver_pasta(caminho)
    if not pasta.is_dir():
        return f"Não encontrei a pasta {pasta}."
    try:
        if _SISTEMA == "Windows":
            os.startfile(str(pasta))  # type: ignore[attr-defined]
        elif _SISTEMA == "Darwin":
            subprocess.Popen(["open", str(pasta)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.Popen(["xdg-open", str(pasta)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as erro:
        return f"Não consegui abrir {pasta}: {erro}"
    _registrar(player, f"Pasta {pasta.name} aberta.")
    return f"Abri a pasta {pasta}."


def automacao(parameters: dict, player=None, speak=None) -> str:
    dados = parameters or {}
    acao = str(dados.get("action") or "").strip().lower().replace(" ", "_").replace("-", "_")
    if acao in {"organize_folder", "organizar_pasta", "organize", "organizar", "organizar_esta_pasta"}:
        caminho = str(dados.get("path") or "Downloads").strip()
        confirmado = dados.get("confirmed") is True
        return _organizar_pasta(caminho, confirmado, player)
    if acao in {"switch_app", "alternar_aplicativo", "focus_app", "trocar_aplicativo", "alternar_app"}:
        return _alternar_aplicativo(str(dados.get("app_name") or ""), player)
    if acao in {"open_folder", "abrir_pasta"}:
        return _abrir_pasta(str(dados.get("path") or "Downloads"), player)
    return "Escolha uma ação: organize_folder, switch_app ou open_folder."


TOOL = {
    "name": "desktop_automation",
    "description": (
        "Automação local do computador. Use para 'organizar esta pasta', 'Organize this folder' ou 'organize my Downloads' e para "
        "'alternar para Chrome', 'switch app to Spotify' ou abrir o Explorador/Finder. A organização sempre começa "
        "com uma prévia detalhada sem mover arquivos. Só defina confirmed=true depois que a pessoa confirmar essa "
        "prévia de forma clara; o motor só moverá os mesmos arquivos se eles não tiverem mudado. A movimentação "
        "pode ser desfeita. Não execute comandos de terminal nem código gerado."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "organize_folder | switch_app | open_folder",
            },
            "path": {
                "type": "STRING",
                "description": "Pasta para organizar ou abrir; padrão: Downloads. Aceita pastas conhecidas ou caminho informado.",
            },
            "confirmed": {
                "type": "BOOLEAN",
                "description": "Use true somente após a pessoa confirmar uma prévia apresentada; caso contrário, mantenha false ou omita.",
            },
            "app_name": {
                "type": "STRING",
                "description": "Nome do aplicativo para colocar em primeiro plano ou abrir, por exemplo Chrome, Spotify, Explorador de Arquivos ou Finder.",
            },
        },
        "required": ["action"],
    },
    "handler": automacao,
}
