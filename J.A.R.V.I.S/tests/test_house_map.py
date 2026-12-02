"""House map spatial tests — isolated via JARVIS_DATA_DIR=tmp_path."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def house_env(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
    for mod in list(sys.modules):
        if mod == "core.paths" or mod.startswith("core.house_map"):
            del sys.modules[mod]
    from core.paths import ensure_data_layout, get_house_map_dir, get_house_dimensions_file
    ensure_data_layout()
    # force default seed
    from core.house_map import ensure_default_dimensions, HouseMapManager
    ensure_default_dimensions()
    return HouseMapManager(), get_house_map_dir(), get_house_dimensions_file()


def test_auto_create_and_area_volume(house_env):
    mgr, hdir, dim = house_env
    assert dim.is_file()
    assert hdir.is_dir()
    data = mgr.load()
    room = data["comodos"]["sala_estar"]
    assert room["area_m2"] == pytest.approx(20.0)
    assert room["volume_m3"] == pytest.approx(56.0)


def test_get_room_synonyms(house_env):
    mgr, _, _ = house_env
    assert mgr.get_room("meu quarto")[0] == "quarto_principal"
    assert mgr.get_room("escritório")[0] == "escritorio"


def test_register_and_route(house_env):
    mgr, _, _ = house_env
    mgr.register_room("garagem", nome_exibicao="Garagem", largura_m=3, comprimento_m=6, conectado_com=["sala_estar"])
    # link sala to garagem
    data = mgr.load()
    data["comodos"]["sala_estar"]["conectado_com"] = list(
        set(data["comodos"]["sala_estar"].get("conectado_com") or []) | {"garagem"}
    )
    mgr._data = data
    mgr.save()
    route = mgr.calculate_route("garagem", "cozinha")
    assert route.get("ok") is True
    assert "path" in route and len(route["path"]) >= 2


def test_btu_estimate(house_env):
    mgr, _, _ = house_env
    est = mgr.estimate_room_needs("escritorio")
    assert est["ok"] is True
    assert est["btu_recomendado"] >= 5000


def test_image_attach(house_env, tmp_path):
    mgr, hdir, _ = house_env
    img = tmp_path / "foto.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
    info = mgr.attach_image("sala", img)
    assert info["image"]
    assert (hdir / info["image"]).is_file()


def test_action_handler(house_env):
    from actions.smarthome.house_map_action import handler
    r = handler(parameters={"action": "summary"})
    assert "m²" in str(r) or "comodos" in str(r).lower() or "done" in str(r).lower()


def test_server_house_routes():
    src = (ROOT / "server" / "app.py").read_text(encoding="utf-8")
    assert "/api/house-map" in src
    assert "/api/house-map/room" in src
    assert "/api/house-map/image/" in src


def test_paths_house_helpers(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
    if "core.paths" in sys.modules:
        del sys.modules["core.paths"]
    from core.paths import get_house_map_dir, get_house_dimensions_file
    assert "house_map" in str(get_house_map_dir())
    assert get_house_dimensions_file().name == "house_dimensions.json"
