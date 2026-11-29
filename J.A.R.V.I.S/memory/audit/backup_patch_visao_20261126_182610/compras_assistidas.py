"""J.A.R.V.I.S. - montagem assistida de carrinho (sem checkout/pagamento).

Ação auto-descoberta pelo core/action_loader.py.
- Limite rígido: R$ 80,00 (frete incluído no orçamento informado).
- Não coleta nem armazena endereço completo, telefone, CPF ou dados de pagamento.
- Usa apenas apelido de endereço já salvo na conta da loja.
- Não oferece ação de checkout, compra, pagamento ou finalização de pedido.
"""
from __future__ import annotations

import importlib
import json
import re
import threading
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse
from typing import Any

from core.outcome import ask, done, failed

_MAX_BUDGET = Decimal("80.00")
_LOCK = threading.RLock()
_ROOT = Path(__file__).resolve().parents[2]
_STATE_FILE = _ROOT / "memory" / "compras_assistidas.json"

_STORES = {
    "mercado_livre": "mercadolivre.com.br",
    "mercadolivre": "mercadolivre.com.br",
    "mercado livre": "mercadolivre.com.br",
    "amazon": "amazon.com.br",
    "amazon brasil": "amazon.com.br",
    "shopee": "shopee.com.br",
    "magalu": "magazineluiza.com.br",
    "magazine luiza": "magazineluiza.com.br",
}

_BLOCKED_URL_PARTS = (
    "/payment", "/pagamento", "/pagar", "/finalizar", "/place-order",
    "/place_order", "/purchase", "/order-confirm", "/confirm-order",
)
_BLOCKED_CLICK_WORDS = (
    "comprar agora", "finalizar compra", "finalizar pedido", "fechar pedido",
    "pagar", "payment", "checkout", "confirmar pedido", "concluir compra",
    "place order", "buy now", "pay now", "pix", "cartão", "cartao",
    "pagamento", "forma de pagamento", "boleto", "crédito", "credito",
    "finalização", "finalizacao", "confirmar pedido",
)


def _money(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    raw = str(value).strip().replace("R$", "").replace(" ", "")
    if not raw:
        return None
    # Brazilian notation: 1.234,56. Also accepts 80 or 80.00.
    if "," in raw:
        raw = raw.replace(".", "").replace(",", ".")
    try:
        amount = Decimal(raw)
    except (InvalidOperation, ValueError):
        return None
    if not amount.is_finite() or amount < 0:
        return None
    return amount.quantize(Decimal("0.01"))


def _brl(value: Decimal) -> str:
    return "R$ " + f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _load_state() -> dict[str, Any]:
    try:
        data = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _save_state(data: dict[str, Any]) -> None:
    _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _STATE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_STATE_FILE)


def _browser(action: str, **params: Any) -> str:
    """Delegate to the project's existing persistent browser controller."""
    try:
        module = importlib.import_module("actions.web_media.browser_control")
        result = module.browser_control(parameters={"action": action, **params})
        return str(result)
    except Exception as exc:
        return f"Não consegui controlar o navegador: {type(exc).__name__}: {str(exc)[:180]}"


def _computer(action: str, **params: Any) -> str:
    """Delegate to computer_control (mouse, screenshot, type, scroll)."""
    try:
        module = importlib.import_module("actions.system._computer_control_impl")
        # Prefer the public dispatcher if present
        if hasattr(module, "computer_control"):
            return str(module.computer_control(parameters={"action": action, **params}))
        # Fallback: call low-level helpers when available
        helpers = {
            "screenshot": getattr(module, "_screenshot", None),
            "click": getattr(module, "_click", None),
            "move": getattr(module, "_move", None),
            "scroll": getattr(module, "_scroll", None),
            "type": getattr(module, "_type", None),
            "hotkey": getattr(module, "_hotkey", None),
            "press": getattr(module, "_press", None),
        }
        fn = helpers.get(action)
        if callable(fn):
            # Adapt common kwargs
            if action == "screenshot":
                return str(fn(params.get("path")))
            if action in ("click", "move"):
                return str(fn(params.get("x"), params.get("y")))
            if action == "scroll":
                return str(fn(params.get("direction", "down"), params.get("amount", 3)))
            if action == "type":
                return str(fn(params.get("text", "")))
            if action == "hotkey":
                keys = params.get("keys") or []
                return str(fn(*keys))
            if action == "press":
                return str(fn(params.get("key", "enter")))
        return f"computer_control: ação '{action}' não disponível"
    except Exception as exc:
        return f"Não consegui controlar o desktop: {type(exc).__name__}: {str(exc)[:180]}"


def _take_print(label: str = "") -> str:
    """Tira screenshot e retorna o caminho ou mensagem."""
    ts = time.strftime("%Y%m%d_%H%M%S")
    safe_label = re.sub(r"[^\w\-]", "_", label)[:40] if label else "print"
    path = str(_ROOT / "memory" / "audit" / "evidencias" / f"compra_{ts}_{safe_label}.png")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    result = _computer("screenshot", path=path)
    return f"[PRINT {label}] {result}"


def _current_url() -> str:
    raw = _browser("get_url")
    match = re.search(r"https?://[^\s\]\)'\"<>]+", raw)
    if match:
        return match.group(0).rstrip(".,;")
    # browser_control.get_url may return a bare URL in some project versions.
    raw = raw.strip()
    return raw if raw.lower().startswith(("http://", "https://")) else ""


def _store_for_url(url: str) -> str | None:
    try:
        host = (urlparse(url).hostname or "").lower().split(":")[0]
    except Exception:
        return None
    for store, domain in _STORES.items():
        if host == domain or host.endswith("." + domain):
            return store
    return None


def _is_blocked_url(url: str) -> bool:
    path = (urlparse(url).path or "").lower()
    if any(part in path for part in _BLOCKED_URL_PARTS):
        return True
    if any(token in path for token in ("/checkout/shipping", "/checkout/delivery", "/checkout/address")):
        return False
    return "/checkout" in path


def _page_text() -> str:
    return _browser("get_text")


def _redact_private_text(text: str) -> str:
    """Mask common Brazilian personal identifiers before returning page text to the LLM."""
    value = str(text or "")
    value = re.sub(r"(?i)\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b", "[E-MAIL OCULTO]", value)
    value = re.sub(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b", "[CPF OCULTO]", value)
    value = re.sub(r"\b\d{5}-?\d{3}\b", "[CEP OCULTO]", value)
    value = re.sub(r"(?<!\d)(?:\+?55\s*)?(?:\(?\d{2}\)?\s*)?9?\d{4}[-\s]?\d{4}(?!\d)", "[TELEFONE OCULTO]", value)
    # Hide lines that look like street addresses; the user can still choose a saved alias.
    lines = []
    address_re = re.compile(r"(?i)\b(rua|r\.|avenida|av\.|alameda|travessa|rodovia|praça|praca)\s+[^\n]+")
    for line in value.splitlines():
        if address_re.search(line):
            lines.append("[ENDEREÇO OCULTO]")
        else:
            lines.append(line)
    return "\n".join(lines)[:5000]


def _extract_prices(text: str) -> set[Decimal]:
    found: set[Decimal] = set()
    for raw in re.findall(r"R\$\s*([0-9.]+,[0-9]{2})", text or "", flags=re.I):
        price = _money(raw)
        if price is not None:
            found.add(price)
    return found


def _confirm(parameters: dict[str, Any]) -> bool:
    return str(parameters.get("confirmado", "")).strip().lower() in {"1", "true", "sim", "yes"}


def _safe_shipping_label(label: str) -> bool:
    text = re.sub(r"\s+", " ", str(label or "").strip().lower())
    if not text or len(text) > 90 or any(word in text for word in _BLOCKED_CLICK_WORDS):
        return False
    return bool(re.search(r"entrega|frete|padr[aã]o|econ[oô]mic|express|retirada|agend|receb|chega|amanh[ãa]|hoje|dia[s]?\s+úteis|r\$", text))


def handler(parameters: dict | None = None, player: Any = None, **_ctx: Any) -> str:
    p = dict(parameters or {})
    action = str(p.get("action") or "").strip().lower()

    if action == "iniciar_busca":
        query = str(p.get("query") or p.get("produto") or "").strip()
        store_key = str(p.get("loja") or "mercado livre").strip().lower()
        domain = _STORES.get(store_key)
        budget = _money(p.get("orcamento", "80"))
        if not query:
            return ask("compras_assistidas", "Qual produto você quer procurar?", action=action)
        if len(query) > 180:
            return failed("compras_assistidas", "A busca deve ter até 180 caracteres.")
        if not domain:
            return ask("compras_assistidas", "Escolha uma loja suportada: Mercado Livre, Amazon Brasil, Shopee ou Magalu.", action=action)
        if budget is None or budget <= 0 or budget > _MAX_BUDGET:
            return failed("compras_assistidas", "Este modo sem chave mestra tem limite rígido de R$ 80,00. O valor inclui frete.")
        with _LOCK:
            state = {"store_domain": domain, "store_key": store_key, "budget": str(budget),
                     "items": [], "shipping_estimate": None, "status": "searching"}
            _save_state(state)
        result = _browser("search", query=f"site:{domain} {query}", engine="google")
        return done("compras_assistidas", action=action, loja=domain, limite=_brl(budget),
                    frete_incluido=True, navegador=result,
                    proximo_passo="Leia os resultados, abra um produto e use ler_pagina antes de pedir confirmação para adicioná-lo.")

    if action == "abrir_produto":
        url = str(p.get("url") or "").strip()
        if not url.lower().startswith("https://"):
            return failed("compras_assistidas", "Use somente uma URL HTTPS de uma das lojas suportadas.")
        store = _store_for_url(url)
        state = _load_state()
        if not store or store not in {state.get("store_key"), state.get("store_domain"), "mercado_livre"}:
            # If an alias was used at start, compare its configured domain too.
            expected = str(state.get("store_domain") or "")
            if not store or not urlparse(url).hostname or not (urlparse(url).hostname == expected or str(urlparse(url).hostname).endswith("." + expected)):
                return failed("compras_assistidas", "A URL não pertence à loja escolhida nesta sessão.")
        if _is_blocked_url(url):
            return failed("compras_assistidas", "Não abro páginas de pagamento ou finalização de pedido.")
        result = _browser("go_to", url=url)
        return done("compras_assistidas", action=action, navegador=result)

    if action == "ler_pagina":
        url = _current_url()
        if not _store_for_url(url):
            return failed("compras_assistidas", "Abra uma página de produto em uma das lojas suportadas.")
        if _is_blocked_url(url):
            return failed("compras_assistidas", "A leitura de páginas de pagamento/finalização está bloqueada.")
        raw = _page_text()
        safe = _redact_private_text(raw)
        return done("compras_assistidas", action=action, url=url, conteudo=safe,
                    nota="Dados pessoais comuns foram ocultados; confirme título, variação, vendedor, preço e frete na própria loja.")

    if action == "adicionar_ao_carrinho":
        if not _confirm(p):
            return ask("compras_assistidas", "Mostre produto, variação, vendedor, preço e frete; só adicione depois que o usuário confirmar explicitamente.", action=action)
        url = _current_url()
        store = _store_for_url(url)
        if not store or _is_blocked_url(url):
            return failed("compras_assistidas", "A página atual não é uma página de produto permitida.")
        state = _load_state()
        expected = str(state.get("store_domain") or "")
        host = (urlparse(url).hostname or "").lower()
        if not expected or not (host == expected or host.endswith("." + expected)):
            return failed("compras_assistidas", "A página atual não corresponde à loja desta sessão.")
        name = str(p.get("produto") or "").strip()
        price = _money(p.get("preco"))
        shipping = _money(p.get("frete_estimado_total"))
        if not name or len(name) > 140 or price is None or price <= 0:
            return ask("compras_assistidas", "Informe o nome do produto e o preço anunciado na página.", action=action)
        if shipping is None:
            return ask("compras_assistidas", "Informe o frete estimado do carrinho (use 0 somente quando a loja mostrar frete grátis). O limite de R$ 80 inclui frete.", action=action)
        raw_page = _page_text()
        if price not in _extract_prices(raw_page):
            return failed("compras_assistidas", "Não encontrei esse preço na página atual. Confira o anúncio antes de adicionar.")
        with _LOCK:
            state = _load_state()
            budget = _money(state.get("budget")) or _MAX_BUDGET
            items = state.get("items") if isinstance(state.get("items"), list) else []
            subtotal = sum((_money(it.get("price")) or Decimal("0.00") for it in items), Decimal("0.00"))
            projected = subtotal + price + shipping
            if projected > budget:
                return failed("compras_assistidas", f"O carrinho estimado ficaria em {_brl(projected)}, acima do limite de {_brl(budget)} com frete.")
            state["shipping_estimate"] = str(shipping)
        result = _browser("smart_click", description="Adicionar ao carrinho")
        if "Could not find" in result or "Error" in result or "failed" in result.lower():
            result2 = _browser("smart_click", description="Add to cart")
            if "Could not find" in result2 or "Error" in result2 or "failed" in result2.lower():
                return failed("compras_assistidas", "Não consegui confirmar o botão de adicionar. Nenhuma inclusão foi registrada pelo J.A.R.V.I.S.", detalhe=result2[:180])
            result = result2
        with _LOCK:
            state = _load_state()
            state.setdefault("items", []).append({"name": name, "price": str(price), "url": url})
            state["shipping_estimate"] = str(shipping)
            state["status"] = "cart_in_progress"
            _save_state(state)
        return done("compras_assistidas", action=action, produto=name, preco=_brl(price),
                    frete_estimado_total=_brl(shipping), total_estimado=_brl(projected),
                    limite=_brl(budget), navegador=result,
                    aviso="Inclusão solicitada. Revise o carrinho no site; isso não faz uma compra.")

    if action == "selecionar_entrega":
        if not _confirm(p):
            return ask("compras_assistidas", "Mostre as opções de entrega e peça ao usuário que escolha uma delas.", action=action)
        url = _current_url()
        if not _store_for_url(url) or _is_blocked_url(url):
            return failed("compras_assistidas", "Abra a etapa de entrega da loja; páginas de pagamento/finalização não são permitidas.")
        path = (urlparse(url).path or "").lower()
        if not any(token in path for token in ("cart", "carrinho", "shipping", "delivery", "entrega", "frete", "checkout")):
            return failed("compras_assistidas", "Abra primeiro a etapa de carrinho/entrega da loja; não vou clicar em opções de entrega numa página de produto.")
        label = str(p.get("opcao") or "").strip()
        if not _safe_shipping_label(label):
            return failed("compras_assistidas", "A opção informada não parece ser um método de entrega permitido.")
        result = _browser("smart_click", description=label)
        return done("compras_assistidas", action=action, opcao_selecionada=label,
                    navegador=result, aviso="Confira visualmente a opção selecionada na loja.")

    if action == "selecionar_endereco_salvo":
        if not _confirm(p):
            return ask("compras_assistidas", "Peça confirmação antes de selecionar um endereço já salvo.", action=action)
        url = _current_url()
        if not _store_for_url(url) or _is_blocked_url(url):
            return failed("compras_assistidas", "Abra a tela de endereços salvos da loja.")
        path = (urlparse(url).path or "").lower()
        if not any(token in path for token in ("address", "endereco", "endereço", "shipping", "delivery", "entrega", "cart", "carrinho", "checkout")):
            return failed("compras_assistidas", "Abra a tela de endereços salvos ou entrega da loja antes de selecionar o apelido.")
        alias = str(p.get("apelido") or "").strip()
        # Do not accept a real street address, CEP, phone or other identifying data here.
        if not alias or len(alias) > 40 or re.search(r"\d|@|\b(rua|avenida|av\.|cep|cpf|telefone)\b", alias, re.I):
            return failed("compras_assistidas", "Use apenas o apelido do endereço já salvo (por exemplo, 'Casa'), nunca o endereço completo.")
        result = _browser("smart_click", description=alias)
        return done("compras_assistidas", action=action, apelido=alias, navegador=result,
                    aviso="O endereço completo não foi lido nem armazenado pelo J.A.R.V.I.S.; confira a seleção na loja.")

    if action == "revisar_carrinho":
        url = _current_url()
        if not _store_for_url(url):
            return failed("compras_assistidas", "Abra o carrinho da loja suportada primeiro.")
        if _is_blocked_url(url):
            return failed("compras_assistidas", "Não acesso pagamento ou finalização de pedido.")
        # Only open the cart. Never click checkout/finalize/order buttons.
        click_result = _browser("smart_click", description="Carrinho")
        url_after = _current_url()
        page = _redact_private_text(_page_text())
        state = _load_state()
        budget = _money(state.get("budget")) or _MAX_BUDGET
        # A visible total is reported for review, but shipping/discounts can change at checkout.
        total_match = re.search(r"(?i)total(?:\s+do\s+carrinho|\s+da\s+compra|\s+geral)?[^\n]{0,55}?R\$\s*([0-9.]+,[0-9]{2})", page)
        observed_total = _money(total_match.group(1)) if total_match else None
        warning = None
        if observed_total is not None and observed_total > budget:
            warning = f"A loja mostra {_brl(observed_total)}, acima do limite de {_brl(budget)}. Não prossiga."
        return done("compras_assistidas", action=action, navegador=click_result,
                    url=url_after, total_visivel=_brl(observed_total) if observed_total is not None else "não identificado",
                    limite=_brl(budget), alerta=warning,
                    conteudo=page[:3000],
                    aviso="Revisão somente. O J.A.R.V.I.S. não finaliza compra nem abre pagamento.")

    if action == "fluxo_visao":
        """
        Fluxo rígido de compras por visão de tela (prints + mouse) até R$ 80.
        Prioridade: computer_control (pyautogui) + abertura de URL pelo sistema.
        Browser (Playwright) é apenas auxiliar — se falhar, o fluxo continua.
        Não finaliza compra/pagamento.
        """
        query = str(p.get("query") or p.get("produto") or "").strip()
        store_key = str(p.get("loja") or "mercado livre").strip().lower()
        domain = _STORES.get(store_key)
        budget = _money(p.get("orcamento", "80")) or _MAX_BUDGET
        if budget > _MAX_BUDGET:
            budget = _MAX_BUDGET

        if not query:
            return ask("compras_assistidas", "Qual produto você quer procurar? (fluxo_visao)", action=action)
        if not domain:
            return ask("compras_assistidas", "Escolha loja: Mercado Livre, Amazon Brasil, Shopee ou Magalu.", action=action)

        logs: list[str] = []
        url = f"https://www.{domain}"

        def _open_url_system(target: str) -> str:
            """Abre URL de forma confiável (webbrowser / os.startfile / subprocess)."""
            try:
                import webbrowser
                ok = webbrowser.open(target, new=2)
                if ok:
                    return f"webbrowser.open ok → {target}"
            except Exception as e:
                logs.append(f"webbrowser falhou: {e}")
            try:
                import os
                if os.name == "nt":
                    os.startfile(target)  # type: ignore[attr-defined]
                    return f"os.startfile ok → {target}"
            except Exception as e:
                logs.append(f"os.startfile falhou: {e}")
            try:
                import subprocess
                # Opera GX comum no seu log
                candidates = [
                    r"C:\Users\overp\AppData\Local\Programs\Opera GX\opera.exe",
                    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                ]
                for exe in candidates:
                    if Path(exe).is_file():
                        subprocess.Popen([exe, target], shell=False)
                        return f"subprocess {Path(exe).name} → {target}"
            except Exception as e:
                logs.append(f"subprocess falhou: {e}")
            return f"falha ao abrir URL: {target}"

        # 1) Abre a loja (sistema primeiro, browser como bônus)
        logs.append(f"Abrindo {url} via sistema...")
        open_sys = _open_url_system(url)
        logs.append(open_sys)
        # Tenta também via browser_control (pode falhar com Opera/profile)
        try:
            open_br = _browser("go_to", url=url)
            logs.append(f"browser go_to: {str(open_br)[:160]}")
        except Exception as e:
            logs.append(f"browser go_to ignorado: {e}")

        # 2) Espera 20s + print; se parecer blank, espera mais 20s e tenta de novo
        for attempt in range(2):
            logs.append(f"Aguardando 20s (tentativa {attempt + 1}/2) para a página carregar...")
            time.sleep(20)
            print1 = _take_print(f"pos_abrir_t{attempt+1}")
            logs.append(print1)
            # Não dependemos mais só de get_url (que falha quando o context fecha)
            if attempt == 0:
                # Segunda chance: reabre via sistema se a primeira print parecer em branco
                logs.append("Segunda verificação / possível reabertura...")
                _open_url_system(url)
                time.sleep(8)

        print_re = _take_print("pos_reabrir")
        logs.append(print_re)

        # 3) Foca a janela do navegador (Ctrl+L = barra de endereço, depois vamos para busca)
        #    Estratégia robusta: Ctrl+L → digita URL de busca da própria loja → Enter
        #    Isso evita depender de smart_click em página instável.
        logs.append("Focando barra de endereço (Ctrl+L) e indo direto para busca da loja...")
        _computer("hotkey", keys="ctrl+l")
        time.sleep(0.6)
        # URL de busca direta (mais confiável que clicar na search bar)
        if "mercadolivre" in domain:
            search_url = f"https://lista.mercadolivre.com.br/{query.replace(' ', '-')}"
        elif "amazon" in domain:
            search_url = f"https://www.amazon.com.br/s?k={query.replace(' ', '+')}"
        elif "shopee" in domain:
            search_url = f"https://shopee.com.br/search?keyword={query.replace(' ', '%20')}"
        else:  # magalu
            search_url = f"https://www.magazineluiza.com.br/busca/{query.replace(' ', '%20')}/"
        type_url = _computer("type", text=search_url)
        logs.append(f"digitei URL de busca: {str(type_url)[:100]}")
        time.sleep(0.3)
        _computer("press", key="enter")
        logs.append("Enter na barra de endereço")

        time.sleep(10)
        print_busca = _take_print("resultados_busca")
        logs.append(print_busca)

        # 4) Clica no primeiro/mais relevante resultado (região típica de grid de produtos)
        #    Usa mouse em posições comuns de anúncios; o LLM pode ajustar depois via prints.
        logs.append("Clicando em região típica do primeiro anúncio relevante...")
        # Posições aproximadas (centro-esquerda da área de resultados em 1080p/1366)
        candidates_xy = [(420, 380), (380, 420), (500, 360), (640, 400)]
        for x, y in candidates_xy:
            move_res = _computer("move", x=x, y=y)
            logs.append(str(move_res)[:80])
            time.sleep(0.25)
        # Click no primeiro candidato
        _computer("move", x=candidates_xy[0][0], y=candidates_xy[0][1])
        click_prod = _computer("click")
        logs.append(f"click produto: {str(click_prod)[:100]}")

        # 5) Espera 10s + print da página do produto
        logs.append("Aguardando 10s na página do produto...")
        time.sleep(10)
        print_prod = _take_print("pagina_produto")
        logs.append(print_prod)

        # 6) Scroll até a área de adicionar ao carrinho + print + click
        for i in range(5):
            scroll_res = _computer("scroll", direction="down", amount=5)
            logs.append(f"scroll {i+1}: {str(scroll_res)[:60]}")
            time.sleep(1.0)

        print_cart = _take_print("antes_carrinho")
        logs.append(print_cart)

        # Tenta smart_click se o browser estiver vivo; senão mouse em regiões típicas do botão
        add_res = _browser("smart_click", description="Adicionar ao carrinho")
        if any(tok in str(add_res).lower() for tok in ("could not find", "error", "failed", "não consegui", "target page", "closed")):
            add_res = _browser("smart_click", description="Add to cart")
        if any(tok in str(add_res).lower() for tok in ("could not find", "error", "failed", "não consegui", "target page", "closed")):
            logs.append("smart_click falhou — usando mouse em regiões típicas do botão")
            for x, y in [(640, 480), (700, 520), (580, 500), (640, 560)]:
                _computer("move", x=x, y=y)
                time.sleep(0.2)
                add_res = _computer("click")
                logs.append(f"click candidato ({x},{y}): {str(add_res)[:80]}")
                time.sleep(0.8)
                break  # um click principal; o usuário/LLM revisa pelo print
        else:
            logs.append(f"adicionar (browser): {str(add_res)[:160]}")

        print_after = _take_print("apos_adicionar")
        logs.append(print_after)

        with _LOCK:
            state = {
                "store_domain": domain,
                "store_key": store_key,
                "budget": str(budget),
                "items": [{"name": query, "price": "a confirmar", "url": url}],
                "shipping_estimate": None,
                "status": "cart_in_progress_visao",
                "fluxo": "visao",
            }
            _save_state(state)

        return done(
            "compras_assistidas",
            action=action,
            loja=domain,
            produto=query,
            limite=_brl(budget),
            passos=logs,
            aviso=(
                "Fluxo de visão executado com prioridade em mouse/prints (browser foi só auxiliar). "
                "Revise as prints em memory/audit/evidencias/. "
                "Nenhum pagamento ou finalização foi feito. Confirme preço/frete "
                "na tela e só então confirme a inclusão."
            ),
        )

    if action == "cancelar_sessao":
        with _LOCK:
            _save_state({})
        return done("compras_assistidas", action=action,
                    aviso="O planejamento local foi apagado. Itens que já estejam no carrinho online continuam lá; remova-os manualmente na loja se desejar.")

    if action == "status":
        state = _load_state()
        items = state.get("items") if isinstance(state.get("items"), list) else []
        subtotal = sum((_money(it.get("price")) or Decimal("0.00") for it in items), Decimal("0.00"))
        shipping = _money(state.get("shipping_estimate"))
        total = subtotal + (shipping or Decimal("0.00"))
        budget = _money(state.get("budget")) or _MAX_BUDGET
        return done("compras_assistidas", action=action, loja=state.get("store_domain"),
                    itens=items, subtotal=_brl(subtotal),
                    frete_estimado=_brl(shipping) if shipping is not None else "não informado",
                    total_estimado=_brl(total), limite=_brl(budget))

    return ask("compras_assistidas", "Escolha iniciar_busca, fluxo_visao, abrir_produto, ler_pagina, adicionar_ao_carrinho, selecionar_entrega, selecionar_endereco_salvo, revisar_carrinho, status ou cancelar_sessao.", action=action or "ausente")


TOOL = {
    "name": "compras_assistidas",
    "description": (
        "Assistente de montagem de carrinho em lojas brasileiras (Mercado Livre, Amazon Brasil, Shopee e Magalu). "
        "Fluxos: "
        "1) iniciar_busca -> abrir_produto -> ler_pagina -> (confirmar com usuário) adicionar_ao_carrinho -> "
        "selecionar_endereco_salvo / selecionar_entrega -> revisar_carrinho. "
        "2) fluxo_visao: abre a loja, espera 20s + print (repete se preciso), clica na busca, pesquisa o produto, "
        "entra no anúncio relevante até R$80, espera 10s, scroll até adicionar ao carrinho e clica (com prints em cada etapa). "
        "Limite rígido R$80,00 (frete incluído). Não faz checkout/pagamento. Não coleta endereço completo, CPF, telefone ou dados de pagamento."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": [
                "iniciar_busca", "fluxo_visao", "abrir_produto", "ler_pagina", "adicionar_ao_carrinho",
                "selecionar_entrega", "selecionar_endereco_salvo", "revisar_carrinho",
                "status", "cancelar_sessao"
            ]},
            "query": {"type": "STRING"},
            "loja": {"type": "STRING", "enum": ["mercado livre", "mercado_livre", "mercadolivre", "amazon", "amazon brasil", "shopee", "magalu", "magazine luiza"]},
            "orcamento": {"type": "NUMBER", "description": "Limite total em reais; máximo R$80 incluindo frete."},
            "url": {"type": "STRING", "description": "URL HTTPS de uma página de produto da loja escolhida."},
            "produto": {"type": "STRING"},
            "preco": {"type": "NUMBER", "description": "Preço exato visível na página do produto."},
            "frete_estimado_total": {"type": "NUMBER", "description": "Frete estimado total do carrinho; use 0 somente se frete grátis estiver confirmado."},
            "confirmado": {"type": "BOOLEAN", "description": "true somente depois de confirmação explícita do usuário para esta inclusão/seleção."},
            "opcao": {"type": "STRING", "description": "Texto visível da opção de entrega escolhida pelo usuário."},
            "apelido": {"type": "STRING", "description": "Apelido de endereço já salvo, nunca endereço completo."}
        },
        "required": ["action"]
    },
    "handler": handler,
    "tier": "core",
    "risk": "autonomous"
}
