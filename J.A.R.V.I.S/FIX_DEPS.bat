@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title JarvisOS — Corrigir dependencias (diagnostico)
echo.
echo === Pasta atual ===
echo %CD%
echo.

set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
set "PIP_EXE=%~dp0.venv\Scripts\pip.exe"

if not exist "%PYTHON_EXE%" (
  echo [1] Criando .venv...
  where py >nul 2>&1
  if not errorlevel 1 (
    py -3 -m venv "%~dp0.venv"
  ) else (
    where python >nul 2>&1
    if errorlevel 1 (
      echo [ERRO] Python nao encontrado no PATH.
      echo Instale Python 3.11 ou 3.12 de python.org e marque "Add python.exe to PATH".
      pause
      exit /b 1
    )
    python -m venv "%~dp0.venv"
  )
)

if not exist "%PYTHON_EXE%" (
  echo [ERRO] .venv\Scripts\python.exe nao existe apos criar venv.
  pause
  exit /b 1
)

echo === Python do venv ===
"%PYTHON_EXE%" --version
"%PYTHON_EXE%" -c "import sys; print(sys.executable); print(sys.version)"
echo.

echo === pip ===
"%PYTHON_EXE%" -m pip --version
if errorlevel 1 (
  echo [AVISO] pip quebrado — tentando garantir pip...
  "%PYTHON_EXE%" -m ensurepip --upgrade
  "%PYTHON_EXE%" -m pip install --upgrade pip setuptools wheel
)
echo.

echo === Tentativa 1: sounddevice isolado ===
"%PYTHON_EXE%" -m pip install --upgrade "sounddevice>=0.4,<1"
if errorlevel 1 (
  echo.
  echo [FALHA tentativa 1] Ver mensagem acima.
  echo.
  echo === Tentativa 2: com --prefer-binary ===
  "%PYTHON_EXE%" -m pip install --prefer-binary "sounddevice>=0.4,<1"
)
if errorlevel 1 (
  echo.
  echo === Tentativa 3: versao fixa + index PyPI ===
  "%PYTHON_EXE%" -m pip install --index-url https://pypi.org/simple/ --prefer-binary sounddevice==0.5.1
)
if errorlevel 1 (
  echo.
  echo === Tentativa 4: pip do sistema no venv ===
  "%PYTHON_EXE%" -m pip install --force-reinstall --no-cache-dir sounddevice
)

echo.
echo === Teste import sounddevice ===
"%PYTHON_EXE%" -c "import sounddevice; print('OK sounddevice', sounddevice.__version__)"
if errorlevel 1 (
  echo.
  echo ============================================================
  echo  SOUNDDEVICE AINDA FALHOU
  echo ============================================================
  echo Possiveis causas:
  echo  1. Sem internet / firewall bloqueando pypi.org
  echo  2. Python 3.13 muito novo — use Python 3.11 ou 3.12
  echo  3. Antares/antivirus bloqueando pip
  echo.
  echo Rode e me mande a saida completa:
  echo   "%PYTHON_EXE%" -m pip install sounddevice -v
  echo.
  echo Ou instale Python 3.12 de:
  echo   https://www.python.org/downloads/release/python-3129/
  echo   (marque Add to PATH, depois APAGUE a pasta .venv e rode este FIX de novo)
  echo ============================================================
  pause
  exit /b 1
)

echo.
echo === Instalando PyQt6 + numpy + dotenv ===
"%PYTHON_EXE%" -m pip install "PyQt6>=6.6,<7" "numpy>=1.24,<3" "python-dotenv>=1.0,<2" "httpx>=0.27,<1"

echo.
echo === requirements.txt (completo, pode demorar) ===
if exist "%~dp0requirements.txt" (
  "%PYTHON_EXE%" -m pip install -r "%~dp0requirements.txt"
) else (
  echo requirements.txt nao encontrado nesta pasta.
)

echo.
echo === Verificacao final ===
"%PYTHON_EXE%" -c "import sounddevice, PyQt6, numpy; print('OK: sounddevice + PyQt6 + numpy')"
if errorlevel 1 (
  echo [FALHA] Ainda faltam pacotes.
  pause
  exit /b 1
)

set "PYTHONPATH=%~dp0"
echo.
echo === Teste preboot ===
if exist "%~dp0main\preboot_loading_screen.py" (
  "%PYTHON_EXE%" -c "import main.preboot_loading_screen; print('OK: main.preboot_loading_screen')"
) else (
  echo [AVISO] main\preboot_loading_screen.py NAO EXISTE
  echo Extraia o ZIP completo do projeto nesta pasta.
  dir "%~dp0main"
)

echo.
echo Pronto. Rode INICIAR_OFFLINE.bat
pause
