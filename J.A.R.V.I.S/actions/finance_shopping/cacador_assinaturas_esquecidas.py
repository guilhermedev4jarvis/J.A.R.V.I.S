"""Action: cacador_assinaturas_esquecidas — detecta cobrancas recorrentes ociosas."""
from __future__ import annotations
from core.outcome import failed


def cacador_assinaturas_esquecidas(parameters=None, player=None, session_memory=None, **ctx):
    try:
        from ._cacador_assinaturas_esquecidas_impl import run
        return run(parameters, player=player, session_memory=session_memory, **ctx)
    except Exception as e:
        return failed("cacador_assinaturas_esquecidas", f"impl error: {e}")


TOOL = {
    "name": "cacador_assinaturas_esquecidas",
    "description": (
        "Analisa extrato CSV/OFX/TXT informado pelo usuário, identifica cobranças em meses distintos "
        "com valores relativamente estáveis e estima custo anual potencial. Não cancela serviços. "
        "Use para 'cacar assinaturas esquecidas', 'verificar servicos recorrentes nao usados'."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "min_months": {"type": "NUMBER", "description": "Mínimo de meses distintos com cobrança (padrão: 3)."},
            "path": {"type": "STRING", "description": "Caminho do extrato CSV/OFX/TXT/PDF com texto."},
            "text": {"type": "STRING", "description": "Conteúdo do extrato colado."},
        },
        "required": [],
    },
    "handler": cacador_assinaturas_esquecidas,
    "tier": "core",
    "risk": "safe",
}