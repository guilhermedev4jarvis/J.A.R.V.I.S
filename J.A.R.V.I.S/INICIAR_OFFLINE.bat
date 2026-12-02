@echo off
setlocal EnableExtensions
cd /d "%~dp0"

REM --- Ollama cold storage (USB HD) + VRAM lock ---
if not defined JARVIS_EXTERNAL_DRIVE set "JARVIS_EXTERNAL_DRIVE=J:\Jarvis_Memory"
if not defined OLLAMA_MODELS set "OLLAMA_MODELS=%JARVIS_EXTERNAL_DRIVE%\Ollama\models"
if not defined OLLAMA_KEEP_ALIVE set "OLLAMA_KEEP_ALIVE=-1"
if not defined OLLAMA_NUM_GPU set "OLLAMA_NUM_GPU=99"
set "OLLAMA_FLASH_ATTENTION=1"
if not defined JARVIS_OFFLINE set "JARVIS_OFFLINE=1"
if not defined JARVIS_TRUST_SESSION set "JARVIS_TRUST_SESSION=1"
if not defined JARVIS_KEEP_EXPLORER set "JARVIS_KEEP_EXPLORER=1"
if not defined JARVIS_FORCE_LOCAL set "JARVIS_FORCE_LOCAL=1"
if not defined LLM_MODEL set "LLM_MODEL=jarvis-os-coder"
if not defined OPENAI_BASE_URL set "OPENAI_BASE_URL=http://127.0.0.1:11434/v1"
if not defined OLLAMA_HOST set "OLLAMA_HOST=http://127.0.0.1:11434"
if exist "%JARVIS_EXTERNAL_DRIVE%" (
  if not defined JARVIS_DATA_DIR set "JARVIS_DATA_DIR=%JARVIS_EXTERNAL_DRIVE%"
) else (
  if not defined JARVIS_DATA_DIR set "JARVIS_DATA_DIR=%~dp0"
  if not exist "%OLLAMA_MODELS%" set "OLLAMA_MODELS=%~dp0Ollama\models"
)
if not exist "%OLLAMA_MODELS%" mkdir "%OLLAMA_MODELS%" 2>nul
if not exist "%JARVIS_DATA_DIR%" mkdir "%JARVIS_DATA_DIR%" 2>nul

echo ============================================================
echo  JarvisOS OFFLINE — %LLM_MODEL%  RTX4050 keep_alive=-1
echo  EXTERNAL=%JARVIS_EXTERNAL_DRIVE%
echo  OLLAMA_MODELS=%OLLAMA_MODELS%
echo  DATA=%JARVIS_DATA_DIR%
echo ============================================================

where ollama >nul 2>&1
if not errorlevel 1 (
  curl -s -o nul -m 2 http://127.0.0.1:11434/api/tags >nul 2>&1
  if errorlevel 1 (
    echo [JARVIS] ollama serve...
    start "" /B ollama serve
    timeout /t 3 /nobreak >nul
  )
)

set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONPATH=%~dp0;%PYTHONPATH%"
set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"

if not exist "%PYTHON_EXE%" (
  echo [JARVIS] Criando ambiente virtual...
  where py >nul 2>&1
  if not errorlevel 1 (
    py -3 -m venv "%~dp0.venv"
  ) else (
    where python >nul 2>&1
    if errorlevel 1 (
      echo [ERRO] Python nao encontrado. Instale Python 3.11+ e marque "Add to PATH".
      pause
      exit /b 9009
    )
    python -m venv "%~dp0.venv"
  )
  if not exist "%PYTHON_EXE%" (
    echo [ERRO] Falha ao criar .venv
    pause
    exit /b 1
  )
)

REM --- Garantir dependencias minimas (sounddevice, PyQt6, numpy) ---
"%PYTHON_EXE%" -c "import sounddevice, PyQt6, numpy" >nul 2>&1
if errorlevel 1 (
  echo [JARVIS] Instalando dependencias core (pode demorar na 1a vez)...
  "%PYTHON_EXE%" -m pip install --upgrade pip
  "%PYTHON_EXE%" -m pip install "sounddevice>=0.4,<1" "PyQt6>=6.6,<7" "numpy>=1.24,<3" "python-dotenv>=1.0,<2" "httpx>=0.27,<1"
  if exist "%~dp0requirements.txt" (
    echo [JARVIS] Instalando requirements.txt completo...
    "%PYTHON_EXE%" -m pip install -r "%~dp0requirements.txt"
  )
  "%PYTHON_EXE%" -c "import sounddevice, PyQt6, numpy" >nul 2>&1
  if errorlevel 1 (
    echo [ERRO] Ainda faltam pacotes. Rode manualmente:
    echo   "%PYTHON_EXE%" -m pip install -r requirements.txt
    pause
    exit /b 1
  )
)

REM === SEMPRE animacoes de boot (preboot + intro) antes do HUD ===
set "JARVIS_FORCE_PREBOOT=1"
set "JARVIS_SKIP_PREBOOT_UI="

echo [JARVIS] Preboot / animacoes...
if exist "%~dp0main\preboot_loading_screen.py" (
  "%PYTHON_EXE%" -m main.preboot_loading_screen 2>nul
  if errorlevel 9009 goto :preboot_file
  if errorlevel 1 (
    "%PYTHON_EXE%" -c "import main.preboot_loading_screen" >nul 2>&1
    if errorlevel 1 goto :preboot_file
  )
  goto :after_preboot
)

:preboot_file
echo [JARVIS] Fallback: executando preboot como script...
if exist "%~dp0main\preboot_loading_screen.py" (
  "%PYTHON_EXE%" "%~dp0main\preboot_loading_screen.py"
) else (
  echo [AVISO] main\preboot_loading_screen.py nao encontrado — pulando animacao.
  echo         Confirme que extraiu o ZIP completo.
)

:after_preboot
if errorlevel 2 (
  echo [JARVIS] Preboot abortado — subindo Windows shell.
  start "" explorer.exe
  exit /b 2
)

REM HUD principal
set "JARVIS_SKIP_PREBOOT=1"
echo [JARVIS] Abrindo HUD...
"%PYTHON_EXE%" -m main
set "JARVIS_EXIT=%ERRORLEVEL%"
if not "%JARVIS_EXIT%"=="0" (
  echo.
  echo [JARVIS] Processo terminou com codigo %JARVIS_EXIT%.
  echo Se faltou modulo, rode:
  echo   "%PYTHON_EXE%" -m pip install -r requirements.txt
  pause
)
exit /b %JARVIS_EXIT%
