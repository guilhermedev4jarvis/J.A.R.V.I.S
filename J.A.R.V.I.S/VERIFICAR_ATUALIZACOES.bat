@echo off
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -c "from core.updater import check_for_updates, read_version; import json; print('Versao local:', read_version()); print(json.dumps(check_for_updates(), indent=2, ensure_ascii=False))"
pause
