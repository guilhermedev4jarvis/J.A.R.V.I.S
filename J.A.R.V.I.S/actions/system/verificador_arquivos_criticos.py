"""Action: verificador de arquivos e sinais críticos do computador."""
from __future__ import annotations

from core.outcome import failed

from ._verificador_arquivos_criticos_impl import run as _run


def verificador_arquivos_criticos(parameters=None, **ctx) -> str:
    try:
        return _run(parameters, **ctx)
    except Exception as e:
        return failed("verificador_arquivos_criticos", str(e)[:200])


TOOL = {
    "name": "verificador_arquivos_criticos",
    "description": (
        "Verifica arquivos críticos do JARVIS e sinais de funcionamento anormal "
        "do computador: CPU/RAM/disco em alerta, processos pesados, serviços "
        "Windows essenciais parados, rede e temperatura. Use quando o usuário "
        "pedir diagnóstico, se algo está estranho, verificação de integridade, "
        "ou 'checa o PC'. Somente leitura — não altera o sistema."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "detail": {
                "type": "STRING",
                "description": "summary (padrão) ou full (inclui discos)",
            },
        },
        "required": [],
    },
    "handler": verificador_arquivos_criticos,
    "tier": "core",
    "risk": "safe",
}
