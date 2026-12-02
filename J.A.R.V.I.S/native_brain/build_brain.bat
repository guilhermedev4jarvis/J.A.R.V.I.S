@echo off
setlocal
cd /d "%~dp0"
python compile_brain.py --force
exit /b %ERRORLEVEL%
