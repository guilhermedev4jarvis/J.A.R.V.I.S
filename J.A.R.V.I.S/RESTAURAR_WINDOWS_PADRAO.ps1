#Requires -Version 5.1
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$RegPath = "HKCU:\Software\Microsoft\Windows NT\CurrentVersion\Winlogon"
$Backup = Join-Path $Root "config\winlogon_shell_backup.txt"
$restore = "explorer.exe"
if (Test-Path $Backup) {
  $b = (Get-Content $Backup -Raw).Trim()
  if ($b) { $restore = $b }
}
try {
  Set-ItemProperty -Path $RegPath -Name Shell -Value "explorer.exe" -Force
  Write-Host "[OK] Winlogon Shell = explorer.exe" -ForegroundColor Green
} catch {
  Write-Host "[ERRO] $($_.Exception.Message)" -ForegroundColor Red
}
# Remove Startup jarvis if user wants pure windows - keep for now
Get-Process explorer -ErrorAction SilentlyContinue | Out-Null
if (-not (Get-Process explorer -ErrorAction SilentlyContinue)) {
  Start-Process explorer.exe
  Write-Host "[OK] explorer.exe iniciado" -ForegroundColor Green
} else {
  # restart explorer to restore taskbar
  try {
    Stop-Process -Name explorer -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 1
    Start-Process explorer.exe
    Write-Host "[OK] explorer reiniciado (barra de tarefas)" -ForegroundColor Green
  } catch {
    Start-Process explorer.exe
  }
}
Write-Host "Desktop/taskbar devem voltar ao normal. Logoff/login se ainda falhar."
