# 4 Frentes — implementação v3.1

## F1 Shell
- `ATIVAR_BOOT_JARVIS.ps1` / `RESTAURAR_WINDOWS_PADRAO.ps1` (HKCU Winlogon Shell)
- `config/ui_theme.json` timeout 5s fallback Windows
- `ui/hud_win32.py` layered/click-through; `ui/bridge.py` overlays visão
- `core/continuous_listen.register_fast_path_hotkey`

## F2 Sinergia
- `core/presence_sentinel.py` PRESENT/IDLE/AWAY + lock + patrol
- `main/background_services.start_all_background`
- `core/screen_context_triggers.py` janela/clipboard/erro → RAG
- `core/routine_nightly.py` pipeline 03:00

## F3 UX
- `providers/tts_emotion.py` calm/normal/alert
- `actions/system/app_audio_mixer.py` ducking pycaw

## F4 Arquitetura
- `core/resource_governor.py` + `config/resource_governor.json` unload VRAM
- `core/paths.get_appdata_root` / frozen → `%APPDATA%\JARVIS_OS`
- `jarvis.spec` + `installer/JarvisOS.iss`
