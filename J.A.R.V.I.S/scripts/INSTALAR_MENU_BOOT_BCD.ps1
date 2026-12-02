#Requires -RunAsAdministrator
#Requires -Version 5.1
<#
  Menu de boot SEGURO via BCD (ferramenta oficial da Microsoft).

  Cria DUAS entradas no Windows Boot Manager (bootmgfw.efi permanece da Microsoft):
    [1] Windows Normal
    [2] Windows + JarvisOS (define flag de usuario e sobe Jarvis no logon)

  NAO substitui, NAO apaga e NAO patcha bootmgfw.efi.
  Reversao: .\REMOVER_MENU_BOOT_BCD.ps1
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
if (Test-Path "J:\J.A.R.V.I.S\INICIAR_OFFLINE.bat") { $Root = "J:\J.A.R.V.I.S" }

Write-Host "=== Menu de boot BCD (seguro) ===" -ForegroundColor Cyan
Write-Host "bootmgfw.efi da Microsoft permanece intacto." -ForegroundColor Green

# Ensure Startup for Jarvis entry path
$startup = [Environment]::GetFolderPath("Startup")
$bat = Join-Path $Root "INICIAR_OFFLINE.bat"
if (-not (Test-Path $bat)) { throw "INICIAR_OFFLINE.bat nao encontrado em $Root" }

$wsh = New-Object -ComObject WScript.Shell
$lnkJarvis = Join-Path $startup "JarvisOS.lnk"
$sc = $wsh.CreateShortcut($lnkJarvis)
$sc.TargetPath = $bat
$sc.WorkingDirectory = $Root
$sc.Save()

# Copy current default Windows entry description for clarity
$bcdOut = bcdedit /enum {current} | Out-String
Write-Host $bcdOut

# Create a copy of the current OS entry for "Windows + JarvisOS"
# bcdedit /copy {current} /d "Windows + JarvisOS"
$copy = bcdedit /copy '{current}' /d "Windows + JarvisOS"
Write-Host $copy
# Parse new GUID from output like: "The entry was successfully copied to {xxxxxxxx-...}"
$guid = $null
if ($copy -match '\{[0-9a-fA-F\-]+\}') { $guid = $Matches[0] }
if (-not $guid) {
  Write-Host "Nao foi possivel ler o GUID da nova entrada. Verifique: bcdedit /enum" -ForegroundColor Yellow
  exit 1
}

# Mark description on current as Windows Normal (optional)
try { bcdedit /set '{current}' description "Windows Normal" | Out-Null } catch {}

# Timeout do menu (segundos) para o usuario escolher
bcdedit /timeout 12 | Out-Null
bcdedit /displayorder '{current}' $guid | Out-Null

# Persist guid for uninstall
$cfg = Join-Path $Root "config\bcd_jarvis_entry.txt"
New-Item -ItemType Directory -Force -Path (Join-Path $Root "config") | Out-Null
Set-Content -Path $cfg -Value $guid -Encoding UTF8

# User env so Jarvis knows it was chosen (set at logon by a tiny companion)
[Environment]::SetEnvironmentVariable("JARVIS_FORCE_PREBOOT", "1", "User")
[Environment]::SetEnvironmentVariable("JARVIS_KEEP_EXPLORER", "1", "User")

Write-Host ""
Write-Host "[OK] Menu de boot configurado:" -ForegroundColor Green
Write-Host "  - Windows Normal"
Write-Host "  - Windows + JarvisOS  ($guid)"
Write-Host "Tempo para escolher: 12 segundos"
Write-Host ""
Write-Host "Ao escolher 'Windows + JarvisOS', o Windows sobe normal e o Jarvis inicia"
Write-Host "no logon com animacoes (Startup). O Boot Manager continua sendo o da Microsoft."
Write-Host ""
Write-Host "Reversao: powershell -ExecutionPolicy Bypass -File .\scripts\REMOVER_MENU_BOOT_BCD.ps1"
