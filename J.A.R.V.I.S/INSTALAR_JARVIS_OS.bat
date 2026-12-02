@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title J.A.R.V.I.S. OS — Instalador
REM Duplo clique: libera ExecutionPolicy só nesta sessão e sobe o instalador mestre
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0INSTALAR_JARVIS_OS.ps1" %*
set "ERR=%ERRORLEVEL%"
if not "%ERR%"=="0" (
  echo.
  echo [JARVIS] Instalador encerrou com codigo %ERR%.
  pause
)
exit /b %ERR%
