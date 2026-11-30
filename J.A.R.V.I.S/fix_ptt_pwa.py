from pathlib import Path

js_p = Path("server/static/app.js")
lines = js_p.read_text(encoding="utf-8").splitlines()

start = next((i for i, l in enumerate(lines) if "micButton = $('mic')" in l), -1)
end = next((i for i in range(start + 1, min(start + 25, len(lines))) if "pointerleave" in lines[i]), -1) if start != -1 else -1

if start != -1 and end != -1:
    replacement = [
        "  const micButton = $('mic');",
        "  micButton.style.touchAction = 'none';",
        "  micButton.style.userSelect = 'none';",
        "  micButton.addEventListener('contextmenu', (e) => e.preventDefault());",
        "  micButton.addEventListener('click', async (e) => {",
        "    if (continuous) return;",
        "    e.preventDefault();",
        "    if (!recording) {",
        "      try {",
        "        await startMic();",
        "        $('mic-label').textContent = 'OUVINDO... (TOQUE P/ ENVIAR)';",
        "      } catch (err) {",
        "        toast(err.message || 'Microfone indisponivel.');",
        "      }",
        "    } else {",
        "      await stopMic();",
        "      $('mic-label').textContent = 'APERTAR PARA FALAR';",
        "    }",
        "  });",
    ]
    new_lines = lines[:start] + replacement + lines[end + 1:]
    txt = "\n".join(new_lines).replace("SEGURE PARA FALAR", "APERTAR PARA FALAR")
    js_p.write_text(txt, encoding="utf-8")
    print(f"[OK] Push-to-Talk aplicado nas linhas {start+1}..{end+1} do app.js!")
else:
    print("[INFO] Trecho encontrado:", lines[max(0, start-2):start+15] if start != -1 else "micButton ausente")

for rel in ("server/static/index.html", "server/static/service-worker.js"):
    p = Path(rel)
    if p.is_file():
        p.write_text(p.read_text(encoding="utf-8").replace("v31", "v32"), encoding="utf-8")
print("[OK] Cache atualizado para v32.")
