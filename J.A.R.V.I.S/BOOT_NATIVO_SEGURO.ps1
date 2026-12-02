#Requires -Version 5.1
<#
  Experiencia "nativa" SEGURA do JarvisOS no Windows.

  O que este script FAZ:
    - Garante explorer.exe (barra de tarefas)
    - Coloca Jarvis no Startup
    - Forca animacoes de preboot a cada login (INICIAR_OFFLINE)

  O que este script NAO FAZ (de proposito):
    - NAO altera bootmgfw.efi (Boot Manager da Microsoft)
    - NAO grava binario nao assinado na particao EFI
    - NAO substitui o Windows Boot Manager

  Substituir bootmgfw.efi quebra Secure Boot, pode impedir o Windows de iniciar
  e exige recuperacao por midia de instalacao. O caminho suportado e:

    [UEFI] -> Windows Boot Manager (Microsoft) -> Winlogon -> explorer + Jarvis

  Personalizacao visual = preboot/intro em tela cheia apos o logon, nao patch EFI.
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
if (Test-Path "J:\J.A.R.V.I.S\INICIAR_OFFLINE.bat") { $Root = "J:\J.A.R.V.I.S" }

Write-Host "=== JarvisOS — boot nativo SEGURO ===" -ForegroundColor Cyan

# Restore shell if previously broken
$RegPath = "HKCU:\Software\Microsoft\Windows NT\CurrentVersion\Winlogon"
Set-ItemProperty -Path $RegPath -Name Shell -Value "explorer.exe" -Force -ErrorAction SilentlyContinue
Write-Host "[OK] Winlogon Shell = explorer.exe" -ForegroundColor Green

if (-not (Get-Process explorer -ErrorAction SilentlyContinue)) {
  Start-Process explorer.exe
}

# Startup
$startup = [Environment]::GetFolderPath("Startup")
$bat = Join-Path $Root "INICIAR_OFFLINE.bat"
$wsh = New-Object -ComObject WScript.Shell
$lnk = Join-Path $startup "JarvisOS.lnk"
$sc = $wsh.CreateShortcut($lnk)
$sc.TargetPath = $bat
$sc.WorkingDirectory = $Root
$sc.Save()
Write-Host "[OK] Startup -> $bat" -ForegroundColor Green

# Force animations
[Environment]::SetEnvironmentVariable("JARVIS_FORCE_PREBOOT", "1", "User")
[Environment]::SetEnvironmentVariable("JARVIS_KEEP_EXPLORER", "1", "User")
[Environment]::SetEnvironmentVariable("JARVIS_TRUST_SESSION", "1", "User")
Write-Host "[OK] JARVIS_FORCE_PREBOOT=1 (animacoes sempre)" -ForegroundColor Green

Write-Host ""
Write-Host "Fluxo real no seu PC:" -ForegroundColor Yellow
Write-Host "  1. Liga -> firmware UEFI"
Write-Host "  2. bootmgfw.efi (Microsoft, intacto)"
Write-Host "  3. Login Windows"
Write-Host "  4. explorer (taskbar) + preboot cinematico Jarvis + HUD"
Write-Host ""
Write-Host "NAO modifique bootmgfw.efi manualmente." -ForegroundColor Red
Write-Host "Teste agora: $bat"
