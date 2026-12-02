# JarvisOS — Windows OS Edition

Extraia para `C:\JARVIS`.

## Setup
```bat
INSTALAR_JARVIS_OS.bat
```
Cria venv, deps, `ollama pull qwen2.5-coder:7b`, `ollama create jarvis-os-coder`.

## Mini Data Center (Sate AX-322)
- Com `J:` conectado: `JARVIS_DATA_DIR=J:\Jarvis_Memory`, `OLLAMA_MODELS=J:\Jarvis_Memory\Ollama`
- Share: `powershell -ExecutionPolicy Bypass -File INSTALAR_JARVIS_OS.ps1 (etapa 5 — SMB)`

## Boot Selector (opcional)
```powershell
powershell -ExecutionPolicy Bypass -File ATIVAR_BOOT_JARVIS.ps1
```
Logoff/login → tela cheia: **[1] JarvisOS** ou **[2] Windows Normal** (timer 10s).
Emergência: `Ctrl+Alt+W` ou `RESTAURAR_WINDOWS_PADRAO.ps1`.

## Início direto
```bat
INICIAR_OFFLINE.bat
INICIAR_BOOT_SELECTOR.bat
```

## Voz / Fast-Path
- "modo jogo" / "abrir fortnite" / "minecraft" → libera VRAM RTX 4050
- "voltar para o jarvisos" → recarrega modelo
- "modo online" / "usar gemini" · "modo offline" / "usar qwen"
- "abrir configurações" (Control Center / F2)

## Hardware
i7-12H · RTX 4050 6GB (`num_gpu 99`, `OLLAMA_FLASH_ATTENTION=1`) · 16GB RAM


## v3.0 GOLD
- Pre-boot cinematográfico: `main/preboot_loading_screen.py`
- Guia: `GUIA_INSTALACAO_COMPLETA.md` + `GUIA_INSTALACAO.html`
