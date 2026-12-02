@echo off
cd /d "%~dp0"
title JarvisOS — Build EXE
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
echo.
echo === Gerando JarvisOS.exe no SEU Windows ===
echo.
"%PY%" -m pip install -U pip pyinstaller PyQt6
if exist requirements.txt "%PY%" -m pip install -r requirements.txt
echo.
echo Compilando (pode demorar varios minutos)...
"%PY%" -m PyInstaller --noconfirm jarvis.spec
if errorlevel 1 (
  echo.
  echo FALHA. Veja erros acima.
  pause
  exit /b 1
)
echo.
echo ============================================
echo  EXE pronto:
echo  %~dp0dist\JarvisOS\JarvisOS.exe
echo ============================================
echo Copie a pasta dist\JarvisOS inteira (nao so o exe).
explorer "%~dp0dist\JarvisOS"
pause
