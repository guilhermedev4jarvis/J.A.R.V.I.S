$ErrorActionPreference = 'Stop'
$PatchRoot = $PSScriptRoot
$PatchProject = Join-Path $PatchRoot 'Jarvis Clean Slate Protocol'
if (-not (Test-Path $PatchProject)) {
    throw "Pasta do patch não encontrada: $PatchProject. Extraia o ZIP inteiro antes de executar."
}

# Localiza a raiz real do J.A.R.V.I.S. sem presumir se existe uma pasta intermediária.
$sourceFile = Get-ChildItem -Path $PatchRoot -Filter 'pushup_counter.py' -File -Recurse -ErrorAction SilentlyContinue |
    Where-Object { $_.Directory.Name -eq 'actions' } | Select-Object -First 1
if ($sourceFile) {
    $ProjectRoot = Split-Path -Parent $sourceFile.Directory.FullName
} else {
    $candidates = @(
        $PatchRoot,
        (Split-Path -Parent $PatchRoot),
        (Join-Path $PatchRoot 'Jarvis Clean Slate Protocol'),
        (Join-Path (Split-Path -Parent $PatchRoot) 'Jarvis Clean Slate Protocol')
    )
    $ProjectRoot = $candidates | Where-Object {
        (Test-Path (Join-Path $_ 'actions\pushup_counter.py')) -and
        (Test-Path (Join-Path $_ 'core\workout_counters.py'))
    } | Select-Object -First 1
}
if (-not $ProjectRoot) {
    throw "Não encontrei actions\pushup_counter.py e core\workout_counters.py. Rode este instalador dentro da pasta onde está o projeto J.A.R.V.I.S."
}
$ProjectRoot = (Resolve-Path $ProjectRoot).Path
Write-Host "Projeto detectado: $ProjectRoot" -ForegroundColor Cyan

$relativeFiles = @(
    'core\muscle_verifier.py',
    'core\virtual_home_map.py',
    'actions\muscle_verifier.py',
    'actions\virtual_home_map.py',
    'dashboard\virtual_home_routes.py',
    'dashboard\static\virtual_home_3d.html'
)
foreach ($relative in $relativeFiles) {
    $src = Join-Path $PatchProject $relative
    if (-not (Test-Path $src)) { throw "Arquivo do patch ausente: $src" }
    $dst = Join-Path $ProjectRoot $relative
    $dstDir = Split-Path -Parent $dst
    New-Item -ItemType Directory -Force -Path $dstDir | Out-Null
    $samePath = [System.IO.Path]::GetFullPath($src).Equals([System.IO.Path]::GetFullPath($dst), [System.StringComparison]::OrdinalIgnoreCase)
    if ($samePath) {
        Write-Host "Já está no destino: $relative" -ForegroundColor Gray
        continue
    }
    if (Test-Path $dst) {
        Copy-Item $dst "$dst.pre_mapa3d.bak" -Force
    }
    Copy-Item $src $dst -Force
    Write-Host "Copiado: $relative" -ForegroundColor Green
}

# Registra o router no FastAPI mantendo o restante de dashboard/server.py intacto.
$server = Join-Path $ProjectRoot 'dashboard\server.py'
if (-not (Test-Path $server)) { throw "Não encontrei $server" }
$content = Get-Content $server -Raw -Encoding UTF8
if ($content -notmatch 'create_virtual_home_router') {
    $anchor = '        app = FastAPI(docs_url=None, redoc_url=None)'
    if (-not $content.Contains($anchor)) { throw 'Não encontrei o ponto seguro de integração em dashboard/server.py; nenhum ajuste foi feito nesse arquivo.' }
    Copy-Item $server "$server.pre_mapa3d.bak" -Force
    $insert = $anchor + "`r`n`r`n        from dashboard.virtual_home_routes import create_virtual_home_router`r`n        app.include_router(create_virtual_home_router(_auth, BASE_DIR, STATIC_DIR))"
    $content = $content.Replace($anchor, $insert)
    Set-Content -Path $server -Value $content -Encoding UTF8
    Write-Host 'Rotas 3D integradas ao dashboard/server.py' -ForegroundColor Green
} else {
    Write-Host 'Rotas 3D já estavam integradas; mantendo a integração existente.' -ForegroundColor Yellow
}

Push-Location $ProjectRoot
try {
    py -m compileall 'actions\muscle_verifier.py' 'core\muscle_verifier.py' 'actions\virtual_home_map.py' 'core\virtual_home_map.py' 'dashboard\virtual_home_routes.py'
    if ($LASTEXITCODE -ne 0) { throw 'A compilação Python falhou.' }
} finally { Pop-Location }
Write-Host ''
Write-Host 'Instalação concluída. Entre no J.A.R.V.I.S. e abra:' -ForegroundColor Cyan
Write-Host 'http://127.0.0.1:8000/virtual-home-3d' -ForegroundColor Green
Write-Host 'As imagens enviadas são guardadas em memory\virtual_home_assets.' -ForegroundColor Gray

