@echo off
cd /d "%~dp0"
echo Restaurando explorer e barra de tarefas...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0RESTAURAR_WINDOWS_PADRAO.ps1"
echo.
echo Se ainda estiver estranho: Ctrl+Shift+Esc - Arquivo - Executar nova tarefa - explorer.exe
pause
