@echo off
title J.A.R.V.I.S. - Servidor 24h
cd /d "%~dp0"
call "%~dp0INICIAR.bat"
set "JARVIS_EXIT=%ERRORLEVEL%"
if not "%JARVIS_EXIT%"=="0" (
  echo J.A.R.V.I.S. encerrou com erro %JARVIS_EXIT%.
  timeout /t 10 /nobreak >nul
)
exit /b %JARVIS_EXIT%
