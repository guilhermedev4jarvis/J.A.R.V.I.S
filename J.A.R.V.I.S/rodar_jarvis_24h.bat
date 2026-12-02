@echo off
title J.A.R.V.I.S. - Servidor 24h
cd /d "%~dp0"
if not defined JARVIS_EXTERNAL_DRIVE set "JARVIS_EXTERNAL_DRIVE=J:\Jarvis_Memory"
if not defined OLLAMA_MODELS set "OLLAMA_MODELS=%JARVIS_EXTERNAL_DRIVE%\Ollama\models"
if not defined OLLAMA_KEEP_ALIVE set "OLLAMA_KEEP_ALIVE=-1"
if not defined OLLAMA_NUM_GPU set "OLLAMA_NUM_GPU=99"
set "OLLAMA_FLASH_ATTENTION=1"
call "%~dp0INICIAR.bat"
set "JARVIS_EXIT=%ERRORLEVEL%"
if not "%JARVIS_EXIT%"=="0" (
  echo J.A.R.V.I.S. encerrou com erro %JARVIS_EXIT%.
  timeout /t 10 /nobreak >nul
)
exit /b %JARVIS_EXIT%
