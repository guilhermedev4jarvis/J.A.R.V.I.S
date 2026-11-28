param(
    [switch]$Startup
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Launcher = Join-Path $Root 'INICIAR.bat'
$Icon = Join-Path $Root 'config\jarvis.ico'
if (-not (Test-Path -LiteralPath $Launcher)) { throw "INICIAR.bat nao encontrado em $Root" }
if (-not (Test-Path -LiteralPath $Icon)) { throw "Icone nao encontrado: $Icon" }

$Wsh = New-Object -ComObject WScript.Shell
$Desktop = [Environment]::GetFolderPath('Desktop')
$Targets = @((Join-Path $Desktop 'J.A.R.V.I.S.lnk'))
if ($Startup) {
    $StartupFolder = [Environment]::GetFolderPath('Startup')
    $Targets += (Join-Path $StartupFolder 'J.A.R.V.I.S.lnk')
}
foreach ($ShortcutPath in $Targets) {
    $Shortcut = $Wsh.CreateShortcut($ShortcutPath)
    $Shortcut.TargetPath = $Launcher
    $Shortcut.WorkingDirectory = $Root
    $Shortcut.IconLocation = "$Icon,0"
    $Shortcut.Description = 'Abre a interface do J.A.R.V.I.S. e solicita a senha mestra na UI.'
    $Shortcut.WindowStyle = 1
    $Shortcut.Save()
    Write-Host "Atalho criado: $ShortcutPath" -ForegroundColor Green
}
Write-Host 'O atalho executa INICIAR.bat; a UI abre antes da autenticacao.' -ForegroundColor Cyan
