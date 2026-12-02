"""Action pública gerada: leitor_png."""
from __future__ import annotations

from core.outcome import failed
from ._leitor_png_impl import run as _run


def leitor_png(parameters=None, **ctx) -> str:
    try:
        return _run(parameters, **ctx)
    except Exception as e:
        return failed("leitor_png", str(e)[:240])


TOOL = {
    "name": "leitor_png",
    "description": 'Cria uma funcionalidade para ler arquivos de imagem com extensão PNG.',
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING"},
            "query": {"type": "STRING"},
            "path": {"type": "STRING", "description": "Caminho local do arquivo PNG."},
            "file": {"type": "STRING"},
            "ocr": {"type": "BOOLEAN", "description": "Executa OCR local opcional se pytesseract estiver instalado."},
            "language": {"type": "STRING"},
        },
        "required": [],
    },
    "handler": leitor_png,
    "tier": "core",
    "risk": "review",
}
