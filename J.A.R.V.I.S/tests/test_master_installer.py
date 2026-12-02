from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def test_master_installer_files():
    assert (ROOT / "INSTALAR_JARVIS_OS.ps1").is_file()
    assert (ROOT / "INSTALAR_JARVIS_OS.bat").is_file()
    ps1 = (ROOT / "INSTALAR_JARVIS_OS.ps1").read_text(encoding="utf-8", errors="replace")
    assert "Ensure-Destination" in ps1 or "Get-PSDrive" in ps1
    assert "OLLAMA_MODELS" in ps1
    assert "instalacao_jarvis.log" in ps1

def test_old_installers_removed():
    assert not (ROOT / "SETUP_OFFLINE.bat").exists()
    assert not (ROOT / "SETUP_OFFLINE.sh").exists()
    assert not (ROOT / "install_24h.ps1").exists()
    assert not (ROOT / "CRIAR_ATALHO.ps1").exists()
    assert not (ROOT / "CONFIGURAR_REDE_DATA_CENTER.ps1").exists()
    assert not (ROOT / "scripts" / "install_ollama_warmup.ps1").exists()
    assert (ROOT / "setup.py").is_file()

def test_warmup_worker_kept():
    assert (ROOT / "scripts" / "jarvis_ollama_warmup.ps1").is_file()
