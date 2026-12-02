#Requires -RunAsAdministrator
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$cfg = Join-Path $Root "config\bcd_jarvis_entry.txt"
if (Test-Path $cfg) {
  $guid = (Get-Content $cfg -Raw).Trim()
  if ($guid -match '^\{.+\}$') {
    bcdedit /delete $guid /f
    Write-Host "Entrada $guid removida." -ForegroundColor Green
  }
  Remove-Item $cfg -Force -ErrorAction SilentlyContinue
} else {
  Write-Host "Nenhum GUID salvo. Liste com: bcdedit /enum" -ForegroundColor Yellow
}
bcdedit /timeout 0 | Out-Null
try { bcdedit /set '{current}' description "Windows 10" | Out-Null } catch {}
try { bcdedit /set '{current}' description "Windows 11" | Out-Null } catch {}
Write-Host "Menu BCD Jarvis removido (bootmgfw.efi nunca foi alterado)."
