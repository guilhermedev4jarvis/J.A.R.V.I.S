@echo off
cd /d "%~dp0"
title JarvisOS — Atualizar por ZIP
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
echo.
echo Cole o caminho completo do ZIP de atualizacao JarvisOS
echo (ex: C:\Users\Voce\Downloads\J.A.R.V.I.S-COMPLETO-v3.8.zip)
echo.
set /p ZIPPATH=ZIP: 
if "%ZIPPATH%"=="" (
  echo Cancelado.
  pause
  exit /b 1
)
"%PY%" -c "from core.updater import apply_zip; import json; print(json.dumps(apply_zip(r'''%ZIPPATH%'''), indent=2, ensure_ascii=False))"
echo.
echo Reinicie o JarvisOS (INICIAR_OFFLINE.bat ou JarvisOS.exe).
pause
