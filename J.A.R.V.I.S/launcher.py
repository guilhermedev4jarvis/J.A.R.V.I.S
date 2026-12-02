import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).parent
else:
    BASE_DIR = Path(__file__).resolve().parent

os.chdir(BASE_DIR)

# 1. Abre a animação de boot no navegador padrão
intro_html = BASE_DIR / "dashboard" / "static" / "jarvis_intro_animation.html"
if intro_html.exists():
    webbrowser.open(intro_html.as_uri())
    time.sleep(5)  # Ajuste para a duração exata (em segundos) da sua animação

# 2. Inicia o núcleo principal do J.A.R.V.I.S.
from main.__main__ import main
main()
