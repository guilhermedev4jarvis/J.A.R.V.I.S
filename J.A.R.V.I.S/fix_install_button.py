from pathlib import Path

js_p = Path("server/static/app.js")
lines = js_p.read_text(encoding="utf-8").splitlines()

start = next((i for i, l in enumerate(lines) if "beforeinstallprompt" in l), -1)
if start != -1:
    end = next((i for i in range(start, min(start + 12, len(lines))) if "$('install').addEventListener" in lines[i]), start + 1)
    replacement = [
        "  window.addEventListener('beforeinstallprompt', (e) => {",
        "    e.preventDefault();",
        "    installPrompt = e;",
        "    if ($('install')) $('install').textContent = 'INSTALAR APP';",
        "  });",
        "  if ($('install')) {",
        "    $('install').addEventListener('click', async () => {",
        "      if (installPrompt) {",
        "        installPrompt.prompt();",
        "        await installPrompt.userChoice;",
        "        installPrompt = null;",
        "        toast('Atalho criado com sucesso!');",
        "        return;",
        "      }",
        "      const isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent);",
        "      if (isIOS) {",
        "        alert('Para criar o atalho no iPhone/iPad:\\n1. Toque no icone Compartilhar (quadrado com seta para cima) na barra do Safari.\\n2. Role e toque em Adicionar a Tela de Inicio.');",
        "      } else {",
        "        alert('Para criar o atalho:\\n- Celular (Chrome/Edge): toque nos 3 pontinhos -> Adicionar a tela inicial / Instalar aplicativo.\\n- PC (Chrome/Edge): clique no icone de instalacao na barra de endereco ou Menu -> Instalar pagina como app.');",
        "      }",
        "    });",
        "  }",
    ]
    js_p.write_text("\n".join(lines[:start] + replacement + lines[end + 1:]), encoding="utf-8")
    print(f"[OK] Botao CRIAR ATALHO conectado nas linhas {start+1}..{end+1} do app.js!")

for rel in ("server/static/index.html", "server/static/service-worker.js"):
    p = Path(rel)
    if p.is_file():
        p.write_text(p.read_text(encoding="utf-8").replace("v33", "v34"), encoding="utf-8")
print("[OK] Cache atualizado para v34.")
