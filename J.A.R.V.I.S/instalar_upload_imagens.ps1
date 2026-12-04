[CmdletBinding()]
param(
    [string]$ProjectRoot = 'C:\Jarvis'
)
$ErrorActionPreference = 'Stop'

$PatchRoot = $PSScriptRoot
$ServerPath = Join-Path $ProjectRoot 'dashboard\server.py'
$RoutesSource = Join-Path $PatchRoot 'dashboard\virtual_home_uploads.py'
$PageSource = Join-Path $PatchRoot 'dashboard\static\virtual_home_uploads.html'
$RoutesTarget = Join-Path $ProjectRoot 'dashboard\virtual_home_uploads.py'
$StaticTargetDir = Join-Path $ProjectRoot 'dashboard\static'
$PageTarget = Join-Path $StaticTargetDir 'virtual_home_uploads.html'
$Marker = '# JARVIS_VIRTUAL_HOME_UPLOADS_INTEGRATION'

function Get-NormalizedPath([string]$Path) {
    return [System.IO.Path]::GetFullPath($Path).TrimEnd([System.IO.Path]::DirectorySeparatorChar, [System.IO.Path]::AltDirectorySeparatorChar)
}

function Copy-IfDifferent([string]$Source, [string]$Destination) {
    $src = Get-NormalizedPath $Source
    $dst = Get-NormalizedPath $Destination
    if ($src -ieq $dst) {
        Write-Host "[INFO] Arquivo já está no destino; cópia ignorada: $Destination" -ForegroundColor Yellow
        return
    }
    Copy-Item -LiteralPath $Source -Destination $Destination -Force
}

Write-Host ''
Write-Host '=== J.A.R.V.I.S. | INSTALADOR DE UPLOAD DE IMAGENS (CORRIGIDO) ===' -ForegroundColor Cyan
Write-Host "Pasta do patch: $PatchRoot"
Write-Host "Projeto:        $ProjectRoot"

foreach ($file in @($ServerPath, $RoutesSource, $PageSource)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
        throw "Arquivo necessário não encontrado: $file`nConfirme se extraiu o patch completo e se -ProjectRoot aponta para C:\Jarvis."
    }
}

New-Item -ItemType Directory -Force -Path $StaticTargetDir | Out-Null
$backupDir = Join-Path $ProjectRoot ('backups\upload_imagens_' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
Copy-Item -LiteralPath $ServerPath -Destination (Join-Path $backupDir 'server.py') -Force

Copy-IfDifferent -Source $RoutesSource -Destination $RoutesTarget
Copy-IfDifferent -Source $PageSource -Destination $PageTarget
Write-Host '[OK] Módulo de upload e página web conferidos/copied.' -ForegroundColor Green

$source = Get-Content -LiteralPath $ServerPath -Raw -Encoding UTF8
if ($source.Contains($Marker)) {
    Write-Host '[INFO] Integração já existe no server.py; nenhuma duplicação será feita.' -ForegroundColor Yellow
} else {
    $matches = [regex]::Matches($source, '(?m)^        return app\s*$')
    if ($matches.Count -eq 0) {
        throw 'Não encontrei o ponto de integração "        return app" em dashboard\server.py. Os arquivos foram preservados, mas server.py não foi alterado. Envie esse arquivo para gerar um instalador compatível.'
    }
    $match = $matches[$matches.Count - 1]
    $integration = @'
        # JARVIS_VIRTUAL_HOME_UPLOADS_INTEGRATION
        try:
            from dashboard.virtual_home_uploads import install_virtual_home_upload_routes
            install_virtual_home_upload_routes(app, _auth, BASE_DIR)
        except Exception as _upload_install_error:
            print(f"[JARVIS Uploads] Não foi possível registrar as rotas: {_upload_install_error}")

'@
    $source = $source.Insert($match.Index, $integration)
    [System.IO.File]::WriteAllText($ServerPath, $source, [System.Text.UTF8Encoding]::new($false))
    Write-Host '[OK] Rotas registradas no dashboard/server.py.' -ForegroundColor Green
}

# Validação sintática sem iniciar o J.A.R.V.I.S.
$python = Get-Command py -ErrorAction SilentlyContinue
if ($python) {
    & py -3 -c "import ast,pathlib; ast.parse(pathlib.Path(r'$RoutesTarget').read_text(encoding='utf-8')); ast.parse(pathlib.Path(r'$ServerPath').read_text(encoding='utf-8')); print('VALIDACAO PYTHON OK')"
    if ($LASTEXITCODE -ne 0) { throw ('A validação de sintaxe Python falhou. O backup de server.py está em: ' + $backupDir) }
} else {
    Write-Warning 'Launcher py não encontrado. A validação sintática deverá ser feita manualmente.'
}

Write-Host ''
Write-Host '[CONCLUIDO] Reinicie o J.A.R.V.I.S. e abra:' -ForegroundColor Green
Write-Host 'https://127.0.0.1:8000/virtual-home/uploads' -ForegroundColor Cyan
Write-Host 'Ou use o endereço HTTPS/IP que o dashboard mostrar.'
Write-Host ''
Write-Host "Backup do server.py: $backupDir"
Write-Host 'python-multipart: py -m pip install python-multipart'
