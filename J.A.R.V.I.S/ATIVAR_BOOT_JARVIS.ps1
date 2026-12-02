#Requires -Version 5.1
<#
  Por padrao: atalho em Startup (Jarvis sobe COM o explorer — barra de tarefas intacta).
  Substituir Winlogon Shell so com -ReplaceShell (nao recomendado; pode deixar desktop estranho).
#>
param(
  [switch]$ReplaceShell
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
if (Test-Path "J:\J.A.R.V.I.S\INICIAR_OFFLINE.bat") { $Root = "J:\J.A.R.V.I.S" }

$startBat = Join-Path $Root "INICIAR_OFFLINE.bat"
if (-not (Test-Path $startBat)) { $startBat = Join-Path $Root "INICIAR.bat" }
if (-not (Test-Path $startBat)) { throw "Nao encontrado INICIAR_OFFLINE.bat em $Root" }

# 1) Sempre: atalho Startup (seguro)
$startup = [Environment]::GetFolderPath("Startup")
$wsh = New-Object -ComObject WScript.Shell
$lnk = Join-Path $startup "JarvisOS.lnk"
$sc = $wsh.CreateShortcut($lnk)
$sc.TargetPath = $startBat
$sc.WorkingDirectory = $Root
$sc.Description = "J.A.R.V.I.S. OS (com explorer)"
$sc.Save()
Write-Host "[OK] Startup: $lnk" -ForegroundColor Green
Write-Host "    Jarvis inicia junto com o Windows SEM remover barra de tarefas." -ForegroundColor Cyan

# 2) Opcional perigoso
if ($ReplaceShell) {
  $ShellTarget = Join-Path $Root "INICIAR_BOOT_SELECTOR.bat"
  $RegPath = "HKCU:\Software\Microsoft\Windows NT\CurrentVersion\Winlogon"
  $Backup = Join-Path $Root "config\winlogon_shell_backup.txt"
  New-Item -ItemType Directory -Force -Path (Join-Path $Root "config") | Out-Null
  $current = (Get-ItemProperty -Path $RegPath -Name Shell -ErrorAction SilentlyContinue).Shell
  if (-not $current) { $current = "explorer.exe" }
  Set-Content -Path $Backup -Value $current -Encoding UTF8
  Set-ItemProperty -Path $RegPath -Name Shell -Value $ShellTarget -Force
  Write-Host "[AVISO] Shell Winlogon substituido. Use RESTAURAR_WINDOWS_PADRAO.ps1 se o desktop sumir." -ForegroundColor Yellow
} else {
  Write-Host "[INFO] Shell do Windows NAO foi alterado (explorer.exe permanece)." -ForegroundColor Green
  Write-Host "       Para modo seletor no logon (avancado): .\ATIVAR_BOOT_JARVIS.ps1 -ReplaceShell" -ForegroundColor DarkGray
}

Write-Host ""
Write-Host "Se o PC ficou estranho apos teste anterior, rode AGORA:" -ForegroundColor Yellow
Write-Host "  powershell -ExecutionPolicy Bypass -File .\RESTAURAR_WINDOWS_PADRAO.ps1"
