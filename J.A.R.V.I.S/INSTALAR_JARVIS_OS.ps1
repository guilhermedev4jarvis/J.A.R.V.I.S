#Requires -Version 5.1
<#
.SYNOPSIS
  Instalador mestre unificado — J.A.R.V.I.S. / JarvisOS Windows Edition
.DESCRIPTION
  Substitui SETUP_OFFLINE, install_24h, install_ollama_warmup, CRIAR_ATALHO e CONFIGURAR_REDE_DATA_CENTER.
  setup.py permanece intacto (estrutura Python).
#>
[CmdletBinding()]
param(
  [string]$DestRoot = "",
  [switch]$NonInteractive,
  [switch]$SkipOllamaPull
)

$ErrorActionPreference = "Continue"
$Script:ProjectSource = Split-Path -Parent $MyInvocation.MyCommand.Path
$Script:DestRoot = $null
$Script:LogPath = $null
$Script:StepStatus = [ordered]@{}
$Script:Cyan = "Cyan"
$Script:Green = "Green"
$Script:Yellow = "Yellow"
$Script:Red = "Red"

function Write-Banner {
  Clear-Host
  Write-Host ""
  Write-Host "  ╔══════════════════════════════════════════════════════════╗" -ForegroundColor Cyan
  Write-Host "  ║           J.A.R.V.I.S.  OS  —  INSTALADOR MESTRE          ║" -ForegroundColor Cyan
  Write-Host "  ║         Windows Edition  ·  Ollama  ·  RTX / Offline      ║" -ForegroundColor Cyan
  Write-Host "  ╚══════════════════════════════════════════════════════════╝" -ForegroundColor Cyan
  Write-Host ""
}

function Write-Log {
  param([string]$Message, [string]$Level = "INFO")
  $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
  $line = "[$ts][$Level] $Message"
  if ($Script:LogPath) {
    try { Add-Content -Path $Script:LogPath -Value $line -Encoding UTF8 } catch {}
  }
  switch ($Level) {
    "ERROR" { Write-Host $line -ForegroundColor Red }
    "WARN"  { Write-Host $line -ForegroundColor Yellow }
    "OK"    { Write-Host $line -ForegroundColor Green }
    default { Write-Host $line -ForegroundColor Gray }
  }
}

function Set-Step {
  param([string]$Name, [string]$Status)
  $Script:StepStatus[$Name] = $Status
  Write-Log "ETAPA $Name => $Status" $(if ($Status -eq "OK") { "OK" } elseif ($Status -eq "FALHA") { "ERROR" } else { "INFO" })
}

function Test-WritablePath {
  param([string]$Path)
  try {
    if (-not (Test-Path $Path)) { New-Item -ItemType Directory -Force -Path $Path | Out-Null }
    $probe = Join-Path $Path ".jarvis_write_probe"
    Set-Content -Path $probe -Value "ok" -Encoding UTF8
    Remove-Item $probe -Force -ErrorAction SilentlyContinue
    return $true
  } catch {
    Write-Log "Sem permissao de escrita em $Path : $($_.Exception.Message)" "ERROR"
    return $false
  }
}

function Get-JDrive {
  return Get-PSDrive -Name J -ErrorAction SilentlyContinue
}

function Ensure-Destination {
  Write-Banner
  Write-Host "  Verificacao da unidade de dados (J:\)" -ForegroundColor Cyan
  Write-Host "  Modelos Ollama, cache de voz e memoria pesada devem ficar isolados do SSD do sistema." -ForegroundColor DarkGray
  Write-Host ""

  $j = Get-JDrive
  if ($j) {
    Write-Host "  [OK] Unidade J: detectada -> $($j.Root)" -ForegroundColor Green
  } else {
    Write-Host "  [!] Unidade J: NAO encontrada neste momento." -ForegroundColor Yellow
  }

  if (-not $NonInteractive) {
    $ans = Read-Host "  A unidade (J:) ja foi criada e formatada corretamente para hospedar o nucleo e os modelos? [S/N]"
  } else {
    $ans = if ($j) { "S" } else { "N" }
  }

  if ($ans -match '^[SsYy]' -and $j) {
    $Script:DestRoot = "J:\J.A.R.V.I.S"
    if (-not (Test-WritablePath "J:\")) {
      Write-Log "J: existe mas nao e gravavel." "ERROR"
    } else {
      New-Item -ItemType Directory -Force -Path $Script:DestRoot | Out-Null
      if (Test-WritablePath $Script:DestRoot) {
        $Script:LogPath = "J:\instalacao_jarvis.log"
        Write-Log "Destino validado: $($Script:DestRoot)"
        return $true
      }
    }
  }

  # Menu se N ou J ausente
  while ($true) {
    Write-Host ""
    Write-Host "  Opcoes:" -ForegroundColor Cyan
    Write-Host "    [1] Abrir Gerenciador de Disco (diskmgmt.msc) e aguardar formatacao de J:"
    Write-Host "    [2] Preparar letra J: em volume existente (digite CONFIRMAR J — operacao sensivel)"
    Write-Host "    [3] Instalar em diretorio alternativo (ex: C:\JARVIS_OS)"
    Write-Host "    [Q] Sair"
    if ($NonInteractive -and $DestRoot) {
      $choice = "3"
    } elseif ($NonInteractive) {
      $choice = "3"
      $DestRoot = "C:\JARVIS_OS"
    } else {
      $choice = Read-Host "  Escolha"
    }

    switch -Regex ($choice) {
      '^1$' {
        Start-Process "diskmgmt.msc"
        Write-Host "  Formate/atribua a letra J: e pressione Enter para revalidar..." -ForegroundColor Yellow
        if (-not $NonInteractive) { [void](Read-Host) }
        $j = Get-JDrive
        if ($j -and (Test-WritablePath "J:\")) {
          $Script:DestRoot = "J:\J.A.R.V.I.S"
          New-Item -ItemType Directory -Force -Path $Script:DestRoot | Out-Null
          $Script:LogPath = "J:\instalacao_jarvis.log"
          Write-Log "J: validada apos diskmgmt."
          return $true
        }
        Write-Log "J: ainda indisponivel." "WARN"
      }
      '^2$' {
        if ($NonInteractive) { Write-Log "Opcao 2 requer interacao." "WARN"; break }
        $confirm = Read-Host "  Digite exatamente CONFIRMAR J para continuar"
        if ($confirm -ne "CONFIRMAR J") {
          Write-Log "Confirmacao cancelada." "WARN"
          break
        }
        Write-Host "  Informe a letra do volume a rotular como J (ex: E) — NAO use a unidade do Windows:" -ForegroundColor Yellow
        $letter = (Read-Host "  Letra atual do volume").Trim().TrimEnd(':').ToUpper()
        if ($letter -match '^[D-Z]$' -and $letter -ne 'C') {
          try {
            Set-Partition -DriveLetter $letter -NewDriveLetter J -ErrorAction Stop
            Write-Log "Letra $letter -> J: aplicada."
            $Script:DestRoot = "J:\J.A.R.V.I.S"
            New-Item -ItemType Directory -Force -Path $Script:DestRoot | Out-Null
            $Script:LogPath = "J:\instalacao_jarvis.log"
            return (Test-WritablePath $Script:DestRoot)
          } catch {
            Write-Log "Falha ao reatribuir letra: $($_.Exception.Message)" "ERROR"
          }
        } else {
          Write-Log "Letra invalida ou protegida." "ERROR"
        }
      }
      '^3$' {
        if (-not $DestRoot) {
          $DestRoot = if ($NonInteractive) { "C:\JARVIS_OS" } else { Read-Host "  Caminho de instalacao (Enter = C:\JARVIS_OS)" }
        }
        if ([string]::IsNullOrWhiteSpace($DestRoot)) { $DestRoot = "C:\JARVIS_OS" }
        $Script:DestRoot = $DestRoot.TrimEnd('\')
        New-Item -ItemType Directory -Force -Path $Script:DestRoot | Out-Null
        if (Test-WritablePath $Script:DestRoot) {
          $Script:LogPath = Join-Path $Script:DestRoot "instalacao_jarvis.log"
          Write-Log "Destino alternativo: $($Script:DestRoot)"
          return $true
        }
      }
      '^[Qq]$' { return $false }
      default { Write-Host "  Opcao invalida." -ForegroundColor Yellow }
    }
  }
}

function Install-DirectoryStructure {
  Set-Step "1_Estrutura" "EM_ANDAMENTO"
  try {
    $src = $Script:ProjectSource
    $dst = $Script:DestRoot
    Write-Log "Copiando projeto de $src para $dst (robocopy)..."
    # Evita copiar venv/cache pesados se existirem na origem
    $xd = @(".venv", "__pycache__", ".pytest_cache", "backups")
    $args = @($src, $dst, "/E", "/XD") + $xd + @("/NFL", "/NDL", "/NJH", "/NJS", "/nc", "/ns", "/np")
    & robocopy @args | Out-Null
    # robocopy exit 0-7 success
    if ($LASTEXITCODE -ge 8) { throw "robocopy falhou codigo $LASTEXITCODE" }

    $dirs = @(
      "Ollama\models",
      "cache\piper", "cache\whisper",
      "memory", "memory\knowledge_docs", "logs"
    )
    $dataRoot = if (Get-JDrive) { "J:\Jarvis_Memory" } else { Join-Path $dst "data" }
    foreach ($d in $dirs) {
      New-Item -ItemType Directory -Force -Path (Join-Path $dataRoot $d) | Out-Null
    }
    New-Item -ItemType Directory -Force -Path (Join-Path $dst "cache") | Out-Null

    # Env for paths
    [Environment]::SetEnvironmentVariable("JARVIS_EXTERNAL_DRIVE", $(if (Get-JDrive) { "J:\Jarvis_Memory" } else { Join-Path $dst "data" }), "User")
    [Environment]::SetEnvironmentVariable("JARVIS_DATA_DIR", $(if (Get-JDrive) { "J:\Jarvis_Memory" } else { Join-Path $dst "data" }), "User")
    if (Get-JDrive) {
      [Environment]::SetEnvironmentVariable("OLLAMA_MODELS", "J:\Jarvis_Memory\Ollama\models", "User")
    } else {
      [Environment]::SetEnvironmentVariable("OLLAMA_MODELS", (Join-Path $dst "Ollama\models"), "User")
    }
    [Environment]::SetEnvironmentVariable("OLLAMA_KEEP_ALIVE", "-1", "User")
    [Environment]::SetEnvironmentVariable("OLLAMA_FLASH_ATTENTION", "1", "User")

    Set-Step "1_Estrutura" "OK"
    return $true
  } catch {
    Write-Log $_.Exception.Message "ERROR"
    Set-Step "1_Estrutura" "FALHA"
    return $false
  }
}

function Install-PythonEnv {
  Set-Step "2_Python" "EM_ANDAMENTO"
  try {
    $dst = $Script:DestRoot
    $py = Get-Command python -ErrorAction SilentlyContinue
    if (-not $py) { $py = Get-Command py -ErrorAction SilentlyContinue }
    if (-not $py) { throw "Python nao encontrado no PATH. Instale Python 3.10+ x64 com Add to PATH." }

    $venvPy = Join-Path $dst ".venv\Scripts\python.exe"
    if (-not (Test-Path $venvPy)) {
      Write-Log "Criando venv..."
      Push-Location $dst
      try {
        & python -m venv .venv 2>$null
        if (-not (Test-Path $venvPy)) { & py -3 -m venv .venv }
      } finally { Pop-Location }
    }
    if (-not (Test-Path $venvPy)) { throw "Falha ao criar .venv" }

    Write-Log "pip install requirements..."
    & $venvPy -m pip install --upgrade pip
    $req = Join-Path $dst "requirements.txt"
    if (Test-Path $req) { & $venvPy -m pip install -r $req }
    $reqV = Join-Path $dst "requirements-voice.txt"
    if (Test-Path $reqV) { & $venvPy -m pip install -r $reqV }
    if (-not $NonInteractive) {
      $h = Read-Host "  Instalar requirements-heavy.txt (opcional, maior)? [N/S]"
      if ($h -match '^[Ss]') {
        $reqH = Join-Path $dst "requirements-heavy.txt"
        if (Test-Path $reqH) { & $venvPy -m pip install -r $reqH }
      }
    }
    # setup.py develop optional light
    $setup = Join-Path $dst "setup.py"
    if (Test-Path $setup) {
      Write-Log "setup.py presente (preservado; install -e opcional)"
      try { & $venvPy -m pip install -e $dst --no-deps 2>$null } catch {}
    }
    Set-Step "2_Python" "OK"
    return $true
  } catch {
    Write-Log $_.Exception.Message "ERROR"
    Set-Step "2_Python" "FALHA"
    return $false
  }
}

function Install-OllamaCore {
  Set-Step "3_Ollama" "EM_ANDAMENTO"
  try {
    $ollama = Get-Command ollama -ErrorAction SilentlyContinue
    if (-not $ollama) {
      Write-Log "Ollama nao encontrado. Baixe em https://ollama.com/download e reinstale esta etapa." "WARN"
      Set-Step "3_Ollama" "FALHA"
      return $false
    }
    $models = [Environment]::GetEnvironmentVariable("OLLAMA_MODELS", "User")
    if (-not $models) {
      $models = if (Get-JDrive) { "J:\Jarvis_Memory\Ollama\models" } else { Join-Path $Script:DestRoot "Ollama\models" }
    }
    New-Item -ItemType Directory -Force -Path $models | Out-Null
    $env:OLLAMA_MODELS = $models
    $env:OLLAMA_KEEP_ALIVE = "-1"
    $env:OLLAMA_FLASH_ATTENTION = "1"

    # serve
    try {
      $null = Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/tags" -UseBasicParsing -TimeoutSec 2
    } catch {
      Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden
      Start-Sleep -Seconds 3
    }

    if (-not $SkipOllamaPull) {
      Write-Log "ollama pull qwen2.5-coder:7b (pode demorar)..."
      & ollama pull qwen2.5-coder:7b
      $mf = Join-Path $Script:DestRoot "Modelfile"
      if (Test-Path $mf) {
        Write-Log "ollama create jarvis-os-coder..."
        & ollama create jarvis-os-coder -f $mf
      }
    }

    # Warmup no Startup (absorve install_ollama_warmup.ps1)
    $startup = [Environment]::GetFolderPath("Startup")
    $ps1Warm = Join-Path $Script:DestRoot "scripts\jarvis_ollama_warmup.ps1"
    if (Test-Path $ps1Warm) {
      $vbs = Join-Path $startup "jarvis_ollama_warmup.vbs"
      $body = @"
Set sh = CreateObject("WScript.Shell")
sh.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""$ps1Warm""", 0, False
"@
      Set-Content -Path $vbs -Value $body -Encoding ASCII
      Write-Log "Warmup registrado em Startup: $vbs"
    }

    # powercfg USB/disk (from old SETUP)
    try {
      powercfg /change disk-timeout-ac 0 | Out-Null
      powercfg /change disk-timeout-dc 0 | Out-Null
      powercfg /SETACVALUEINDEX SCHEME_CURRENT 2a737441-1930-4402-8d77-b2bebba308a3 48e6b7a6-50f5-4782-a5d4-53bb8f07e226 0 | Out-Null
      powercfg /SETDCVALUEINDEX SCHEME_CURRENT 2a737441-1930-4402-8d77-b2bebba308a3 48e6b7a6-50f5-4782-a5d4-53bb8f07e226 0 | Out-Null
      powercfg /SETACTIVE SCHEME_CURRENT | Out-Null
    } catch {}

    Set-Step "3_Ollama" "OK"
    return $true
  } catch {
    Write-Log $_.Exception.Message "ERROR"
    Set-Step "3_Ollama" "FALHA"
    return $false
  }
}

function Install-VoiceCache {
  Set-Step "4_Voz" "EM_ANDAMENTO"
  try {
    $cache = if (Get-JDrive) { "J:\Jarvis_Memory\cache" } else { Join-Path $Script:DestRoot "cache" }
    New-Item -ItemType Directory -Force -Path (Join-Path $cache "piper") | Out-Null
    New-Item -ItemType Directory -Force -Path (Join-Path $cache "whisper") | Out-Null
    # Dependencias de voz ja tentadas na etapa Python; aqui so garante pastas
    Write-Log "Pastas de voz: $cache\piper e whisper"
    Set-Step "4_Voz" "OK"
    return $true
  } catch {
    Write-Log $_.Exception.Message "ERROR"
    Set-Step "4_Voz" "FALHA"
    return $false
  }
}

function Install-WindowsIntegration {
  Set-Step "5_Windows" "EM_ANDAMENTO"
  try {
    $dst = $Script:DestRoot
    if (-not $NonInteractive) {
      $desk = Read-Host "  Criar atalho na Area de Trabalho? [S/N]"
      if ($desk -match '^[Ss]') {
        $wsh = New-Object -ComObject WScript.Shell
        $lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "JarvisOS.lnk"
        $sc = $wsh.CreateShortcut($lnk)
        $sc.TargetPath = Join-Path $dst "INICIAR_OFFLINE.bat"
        $sc.WorkingDirectory = $dst
        $sc.Description = "J.A.R.V.I.S. OS Offline"
        $sc.Save()
        Write-Log "Atalho: $lnk"
      }

      $svc = Read-Host "  Ativar inicio 24h (Startup + warmup)? [S/N]"
      if ($svc -match '^[Ss]') {
        $startup = [Environment]::GetFolderPath("Startup")
        $bat = Join-Path $dst "rodar_jarvis_24h.bat"
        if (Test-Path $bat) {
          $wsh = New-Object -ComObject WScript.Shell
          $lnk = Join-Path $startup "JarvisOS_24h.lnk"
          $sc = $wsh.CreateShortcut($lnk)
          $sc.TargetPath = $bat
          $sc.WorkingDirectory = $dst
          $sc.Save()
          Write-Log "24h Startup: $lnk"
        }
      }

      $net = Read-Host "  Configurar share de rede Jarvis_Memory (SMB)? [N/S]"
      if ($net -match '^[Ss]' -and (Get-JDrive)) {
        $path = "J:\Jarvis_Memory"
        New-Item -ItemType Directory -Force -Path $path | Out-Null
        try {
          if (-not (Get-SmbShare -Name "Jarvis_Memory" -ErrorAction SilentlyContinue)) {
            New-SmbShare -Name "Jarvis_Memory" -Path $path -FullAccess "Everyone" -ErrorAction Stop
          }
          Write-Log "Share \\$env:COMPUTERNAME\Jarvis_Memory"
        } catch {
          Write-Log "Share SMB falhou (precisa admin): $($_.Exception.Message)" "WARN"
        }
      }

      $boot = Read-Host "  Iniciar Jarvis no logon (Startup, SEM substituir explorer)? [S/N]"
      if ($boot -match '^[Ss]') {
        $ativar = Join-Path $dst "ATIVAR_BOOT_JARVIS.ps1"
        if (Test-Path $ativar) {
          & powershell -NoProfile -ExecutionPolicy Bypass -File $ativar
        }
      }
      Write-Host "  (Nao altera barra de tarefas. Recuperacao: REPARAR_WINDOWS.bat)" -ForegroundColor DarkGray
    }
    Set-Step "5_Windows" "OK"
    return $true
  } catch {
    Write-Log $_.Exception.Message "ERROR"
    Set-Step "5_Windows" "FALHA"
    return $false
  }
}

function Show-FinalReport {
  Write-Host ""
  Write-Host "  ══════════════ RELATORIO FINAL ══════════════" -ForegroundColor Cyan
  foreach ($k in $Script:StepStatus.Keys) {
    $st = $Script:StepStatus[$k]
    $color = if ($st -eq "OK") { "Green" } elseif ($st -eq "FALHA") { "Red" } else { "Yellow" }
    Write-Host ("  [{0}] {1}" -f $st, $k) -ForegroundColor $color
  }
  Write-Host ""
  Write-Host "  Log completo: $Script:LogPath" -ForegroundColor Cyan
  Write-Host "  Destino:      $Script:DestRoot" -ForegroundColor Cyan
  Write-Host ""
  $failed = $Script:StepStatus.Values | Where-Object { $_ -eq "FALHA" }
  if ($failed -and -not $NonInteractive) {
    $open = Read-Host "  Abrir log no Bloco de Notas? [S/N]"
    if ($open -match '^[Ss]' -and $Script:LogPath) {
      Start-Process notepad.exe -ArgumentList $Script:LogPath
    }
  }
}

# -------------------- MAIN --------------------
Write-Banner
if (-not (Ensure-Destination)) {
  Write-Host "Instalacao cancelada." -ForegroundColor Yellow
  exit 1
}

if (-not $Script:LogPath) {
  $Script:LogPath = Join-Path $Script:DestRoot "instalacao_jarvis.log"
}
Write-Log "=== INICIO instalacao JarvisOS ==="
Write-Log "Source=$($Script:ProjectSource) Dest=$($Script:DestRoot)"

if (-not $NonInteractive) {
  Write-Host ""
  Write-Host "  [C] Instalacao Completa Recomendada" -ForegroundColor Cyan
  Write-Host "  [1] So estrutura   [2] Python   [3] Ollama   [4] Voz   [5] Windows"
  Write-Host "  [A] Todas as etapas na ordem"
  $mode = Read-Host "  Escolha"
} else {
  $mode = "C"
}

$run = @{
  1 = $false; 2 = $false; 3 = $false; 4 = $false; 5 = $false
}
if ($mode -match '^[CcAa]') {
  $run[1] = $run[2] = $run[3] = $run[4] = $run[5] = $true
} else {
  foreach ($ch in $mode.ToCharArray()) {
    if ($ch -match '[1-5]') { $run[[int][string]$ch] = $true }
  }
}

if ($run[1]) { Install-DirectoryStructure | Out-Null }
if ($run[2]) { Install-PythonEnv | Out-Null }
if ($run[3]) { Install-OllamaCore | Out-Null }
if ($run[4]) { Install-VoiceCache | Out-Null }
if ($run[5]) { Install-WindowsIntegration | Out-Null }

Write-Log "=== FIM instalacao ==="
Show-FinalReport
exit 0
