# J.A.R.V.I.S. Windows OS — Pacote Completo (conversa consolidada)

## O que este ZIP inclui

- **Instalador mestre:** `INSTALAR_JARVIS_OS.bat` / `INSTALAR_JARVIS_OS.ps1` (substitui SETUP_OFFLINE, install_24h, etc.)
- **setup.py** preservado
- **Boot cinematográfico:** `main/preboot_loading_screen.py` + `boot_selector.py` (4 estágios)
- **HTML/assets:** `dashboard/static/preboot_ollama.html`, `jarvis_intro_animation.html`, vídeo loop, wallpapers `bg_01`–`bg_08`
- **Ollama VRAM:** `OLLAMA_MODELS` → `J:\Jarvis_Memory\Ollama\models`, `keep_alive -1`, warmup em `scripts/jarvis_ollama_warmup.ps1`
- **4 frentes:** shell HKCU, presence sentinel, resource governor, audio ducking, APPDATA paths
- **Paths:** `J:\Jarvis_Memory` (dados/modelos), código em destino da instalação

## Instalação rápida

1. Extraia este ZIP
2. Duplo clique em `INSTALAR_JARVIS_OS.bat`
3. Confirme unidade `J:` (ou caminho alternativo)
4. Escolha instalação completa
5. Inicie com `INICIAR_OFFLINE.bat` ou boot selector

## Emergência shell

`RESTAURAR_WINDOWS_PADRAO.ps1` ou `Ctrl+Alt+W` no seletor
