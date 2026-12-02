# JarvisOS — silent Ollama VRAM warmup (login)
# Pulls qwen/jarvis-os-coder from J: into RTX 4050 and locks keep_alive=-1
$ErrorActionPreference = "SilentlyContinue"
$ext = $env:JARVIS_EXTERNAL_DRIVE
if (-not $ext) { $ext = "J:\Jarvis_Memory" }
$env:JARVIS_EXTERNAL_DRIVE = $ext
$env:OLLAMA_MODELS = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $ext "Ollama\models" }
$env:OLLAMA_KEEP_ALIVE = "-1"
$env:OLLAMA_NUM_GPU = "99"
$env:OLLAMA_FLASH_ATTENTION = "1"

$model = if ($env:LLM_MODEL) { $env:LLM_MODEL } else { "jarvis-os-coder" }
$fallbackModel = "qwen2.5-coder:7b"
$logDir = Join-Path $env:LOCALAPPDATA "JarvisOS\logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir "ollama_warmup.log"

function Write-Log($msg) {
  $line = "$(Get-Date -Format o) $msg"
  Add-Content -Path $log -Value $line -Encoding UTF8
}

Write-Log "warmup start models=$($env:OLLAMA_MODELS) model=$model"

# Wait up to 15s for J:
$deadline = (Get-Date).AddSeconds(15)
while (-not (Test-Path "J:\")) {
  if ((Get-Date) -gt $deadline) { Write-Log "J: not present — using fallback paths"; break }
  Start-Sleep -Milliseconds 500
}
if (Test-Path $ext) {
  New-Item -ItemType Directory -Force -Path $env:OLLAMA_MODELS | Out-Null
}

# Ensure ollama serve
$tagsOk = $false
try {
  $r = Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 2 -UseBasicParsing
  if ($r.StatusCode -eq 200) { $tagsOk = $true }
} catch {}
if (-not $tagsOk) {
  Write-Log "starting ollama serve"
  Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden
  Start-Sleep -Seconds 3
}

# Wait for API up to ~30s
$apiReady = $false
for ($i = 0; $i -lt 15; $i++) {
  try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3 -UseBasicParsing
    if ($r.StatusCode -eq 200) { $apiReady = $true; break }
  } catch {}
  Start-Sleep -Seconds 2
}
if (-not $apiReady) { Write-Log "API not ready — abort"; exit 1 }

$body = @{ model = $model; prompt = "ok"; stream = $false; keep_alive = -1 } | ConvertTo-Json -Compress
try {
  Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/generate" -Method POST -Body $body -ContentType "application/json" -TimeoutSec 600 -UseBasicParsing | Out-Null
  Write-Log "warmup OK model=$model keep_alive=-1"
} catch {
  Write-Log "primary model failed, trying $fallbackModel : $($_.Exception.Message)"
  $body2 = @{ model = $fallbackModel; prompt = "ok"; stream = $false; keep_alive = -1 } | ConvertTo-Json -Compress
  try {
    Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/generate" -Method POST -Body $body2 -ContentType "application/json" -TimeoutSec 600 -UseBasicParsing | Out-Null
    Write-Log "warmup OK model=$fallbackModel"
  } catch {
    Write-Log "warmup FAILED: $($_.Exception.Message)"
    exit 2
  }
}
exit 0
