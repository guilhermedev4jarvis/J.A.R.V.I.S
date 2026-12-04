[CmdletBinding()]
param(
    [string]$ProjectRoot = "",
    [switch]$NoPush
)
$ErrorActionPreference = 'Stop'
$PackageRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Overlay = Join-Path $PackageRoot 'overlay'

if (-not $ProjectRoot) {
    $ProjectRoot = (Get-Location).Path
}
$ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
if (-not (Test-Path (Join-Path $ProjectRoot 'main.py')) -or
    -not (Test-Path (Join-Path $ProjectRoot 'core/gemini.py')) -or
    -not (Test-Path (Join-Path $ProjectRoot 'dashboard/server.py'))) {
    throw "ProjectRoot não parece ser 'Jarvis Clean Slate Protocol'. Informe -ProjectRoot com a pasta que contém main.py, core e dashboard."
}

Write-Host '[1/5] Copiando os arquivos Android...' -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path (Join-Path $ProjectRoot 'android') | Out-Null
Copy-Item -LiteralPath (Join-Path $Overlay 'run_android.py') -Destination (Join-Path $ProjectRoot 'run_android.py') -Force
Copy-Item -LiteralPath (Join-Path $Overlay 'android/install_termux.sh') -Destination (Join-Path $ProjectRoot 'android/install_termux.sh') -Force
Copy-Item -LiteralPath (Join-Path $Overlay 'android/apply_android_patch.py') -Destination (Join-Path $ProjectRoot 'android/apply_android_patch.py') -Force
Copy-Item -LiteralPath (Join-Path $Overlay 'android/requirements-termux.txt') -Destination (Join-Path $ProjectRoot 'android/requirements-termux.txt') -Force
Copy-Item -LiteralPath (Join-Path $Overlay 'android/README_TERMUX.md') -Destination (Join-Path $ProjectRoot 'android/README_TERMUX.md') -Force
Copy-Item -LiteralPath (Join-Path $Overlay 'ANDROID_TERMUX.md') -Destination (Join-Path $ProjectRoot 'ANDROID_TERMUX.md') -Force

Write-Host '[2/5] Aplicando alterações aos arquivos existentes (com backup)...' -ForegroundColor Cyan
$Python = Get-Command py -ErrorAction SilentlyContinue
if ($Python) { & py -3 (Join-Path $ProjectRoot 'android/apply_android_patch.py') $ProjectRoot }
else { & python (Join-Path $ProjectRoot 'android/apply_android_patch.py') $ProjectRoot }
if ($LASTEXITCODE -ne 0) { throw 'O patch falhou. Nenhum commit foi criado.' }

Write-Host '[3/5] Verificando diff...' -ForegroundColor Cyan
Push-Location $ProjectRoot
try {
    git rev-parse --is-inside-work-tree | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'A pasta não é um clone Git.' }
    git diff --check
    if ($LASTEXITCODE -ne 0) { throw 'git diff --check encontrou problemas.' }

    Write-Host '[4/5] Preparando apenas os arquivos afetados...' -ForegroundColor Cyan
    git add -- run_android.py android/install_termux.sh android/apply_android_patch.py android/requirements-termux.txt android/README_TERMUX.md ANDROID_TERMUX.md core/gemini.py main.py dashboard/server.py dashboard/static/jarvis_app.html
    if ($LASTEXITCODE -ne 0) { throw 'git add falhou.' }
    git diff --cached --quiet
    if ($LASTEXITCODE -eq 0) {
        Write-Host 'Nenhuma alteração nova para commitar.' -ForegroundColor Yellow
        return
    }
    git commit -m 'Add Android 11 Termux runtime and Vertex Express chat support'
    if ($LASTEXITCODE -ne 0) { throw 'Commit falhou. Confira git config user.name e user.email.' }

    if (-not $NoPush) {
        Write-Host '[5/5] Enviando para o GitHub...' -ForegroundColor Cyan
        $Branch = (git branch --show-current).Trim()
        if (-not $Branch) { throw 'Não foi possível identificar a branch atual.' }
        git push -u origin $Branch
        if ($LASTEXITCODE -ne 0) {
            throw 'Push não concluído. Configure autenticação GitHub (PAT ou SSH) e rode o script novamente; o commit local foi preservado.'
        }
        Write-Host "Concluído: alterações enviadas para origin/$Branch." -ForegroundColor Green
    } else {
        Write-Host 'Commit local concluído; push pulado por -NoPush.' -ForegroundColor Green
    }
} finally {
    Pop-Location
}
