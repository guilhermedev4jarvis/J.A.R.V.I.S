"""Action: top consumidores de memória (RAM) e maiores arquivos em disco."""
from __future__ import annotations

from core.outcome import failed

from ._top_memoria_impl import run as _run


def top_memoria(parameters=None, **ctx) -> str:
    try:
        return _run(parameters, **ctx)
    except Exception as e:
        return failed("top_memoria", str(e)[:200])


TOOL = {
    "name": "top_memoria",
    "description": (
        "Lista o que mais consome memória neste computador. "
        "mode=ram (padrão): processos com maior uso de RAM em MB. "
        "mode=disk: maiores arquivos nas pastas do usuário (Downloads, Desktop, Documentos, Temp). "
        "mode=both: os dois. "
        "Use quando o usuário perguntar o que está pesando a memória, quais programas usam mais RAM, "
        "quais arquivos estão ocupando espaço, ou por que o PC está lento por falta de memória. "
        "Somente leitura — não fecha processos nem apaga arquivos."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "mode": {
                "type": "STRING",
                "description": "ram | disk | both",
            },
            "limit": {
                "type": "INTEGER",
                "description": "Quantos itens retornar (3-25, padrão 10)",
            },
            "min_mb": {
                "type": "NUMBER",
                "description": "No modo disk, tamanho mínimo do arquivo em MB (padrão 80)",
            },
            "path": {
                "type": "STRING",
                "description": "Pasta extra para varrer no modo disk",
            },
        },
        "required": [],
    },
    "handler": top_memoria,
    "tier": "core",
    "risk": "safe",
}
