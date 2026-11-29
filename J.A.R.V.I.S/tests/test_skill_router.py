from __future__ import annotations

import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.skill_router import rank_tools, select_tools


def test_router_prefers_semantic_name_and_caps_tools():
    declarations = [
        {"name": "weather_report", "description": "Consulta clima e previsão", "parameters": {"type": "OBJECT", "properties": {}}},
        {"name": "open_app", "description": "Abre aplicativo Windows", "parameters": {"type": "OBJECT", "properties": {}}},
        {"name": "bank_statement", "description": "Analisa extrato bancário", "parameters": {"type": "OBJECT", "properties": {}}},
        *[{"name": f"misc_tool_{i}", "description": "Ferramenta genérica", "parameters": {"type": "OBJECT", "properties": {}}} for i in range(12)],
    ]
    ranked = rank_tools("qual a previsão do clima para hoje?", declarations, limit=8)
    assert ranked
    assert ranked[0][0]["name"] == "weather_report"
    assert len(select_tools("clima previsão", declarations, limit=8)) <= 8


def test_router_is_local_deterministic_and_has_fallback():
    decls = [{"name": "alpha", "description": "ação um"}, {"name": "beta", "description": "ação dois"}]
    assert [x[0]["name"] for x in rank_tools("consulta sem correspondência", decls)] == ["alpha", "beta"]
    assert rank_tools("abrir navegador", decls) == rank_tools("abrir navegador", decls)
