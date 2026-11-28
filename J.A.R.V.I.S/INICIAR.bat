@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title J.A.R.V.I.S. — MARK LXI
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"

if not exist "%PYTHON_EXE%" (
  echo [JARVIS] Criando ambiente virtual do projeto...
  where py >nul 2>&1
  if not errorlevel 1 (
    py -3 -m venv "%~dp0.venv"
  ) else (
    where python >nul 2>&1
    if errorlevel 1 (
      echo [ERRO] Python nao encontrado. Instale Python 3.11 ou superior.
      pause
      exit /b 9009
    )
    python -m venv "%~dp0.venv"
  )
  if errorlevel 1 (
    echo [ERRO] Nao foi possivel criar o ambiente virtual.
    pause
    exit /b 1
  )
)

if not exist "%PYTHON_EXE%" (
  echo [ERRO] O Python do ambiente virtual nao foi encontrado.
  pause
  exit /b 1
)

"%PYTHON_EXE%" -c "import PyQt6" >nul 2>&1
if errorlevel 1 (
  echo [JARVIS] Instalando dependencias do projeto...
  "%PYTHON_EXE%" -m pip install --upgrade pip
  if errorlevel 1 (
    echo [ERRO] Falha ao atualizar pip.
    pause
    exit /b 1
  )
  "%PYTHON_EXE%" -m pip install -r "%~dp0requirements.txt"
  if errorlevel 1 (
    echo [ERRO] Falha ao instalar requirements.txt.
    pause
    exit /b 1
  )
)

echo [JARVIS] Abrindo a interface. A senha sera solicitada na propria UI...
"%PYTHON_EXE%" -m main
set "JARVIS_EXIT=%ERRORLEVEL%"
if not "%JARVIS_EXIT%"=="0" (
  echo.
  echo [JARVIS] O processo terminou com codigo %JARVIS_EXIT%.
  pause
)
exit /b %JARVIS_EXIT%
