"""Remote PWA route and static asset checks (no FastAPI runtime required)."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def test_static_assets():
    static = ROOT / "server" / "static"
    assert (static / "index.html").is_file()
    assert (static / "app.js").is_file()
    assert (static / "jarvisos-panel.js").is_file()

def test_api_routes_in_source():
    src = (ROOT / "server" / "app.py").read_text(encoding="utf-8")
    for route in ("/api/health", "/api/telemetry", "/api/control-center", "/api/system/game-mode"):
        assert route in src

def test_index_has_mode_badge():
    idx = (ROOT / "server/static/index.html").read_text(encoding="utf-8", errors="ignore")
    assert "mode-badge" in idx
