"""Leitor seguro de metadados PNG e OCR opcional local."""
from __future__ import annotations

from pathlib import Path
from core.outcome import ask, done, failed

_MAX_BYTES = 25 * 1024 * 1024

def run(parameters=None, **_ctx) -> str:
    params = dict(parameters or {})
    path_text = str(params.get("path") or params.get("file") or params.get("query") or "").strip().strip('"')
    if not path_text:
        return ask("leitor_png", "Informe o caminho do arquivo PNG (path=...).")
    path = Path(path_text).expanduser()
    if path.suffix.lower() != ".png":
        return failed("leitor_png", "O arquivo precisa ter extensão .png.")
    if not path.is_file():
        return failed("leitor_png", "Arquivo PNG não encontrado.")
    try:
        size = path.stat().st_size
        if size <= 0 or size > _MAX_BYTES:
            return failed("leitor_png", "O PNG está vazio ou excede o limite de 25 MB.", bytes=size)
        from PIL import Image
        with Image.open(path) as image:
            if image.format != "PNG":
                return failed("leitor_png", "O conteúdo do arquivo não é um PNG válido.")
            image.verify()
        with Image.open(path) as image:
            info = {str(k)[:80]: str(v)[:300] for k, v in list(image.info.items())[:20]}
            width, height, mode = image.width, image.height, image.mode
            ocr_text = ""
            use_ocr = params.get("ocr", False)
            if isinstance(use_ocr, str):
                use_ocr = use_ocr.strip().lower() in ("1", "true", "yes", "sim")
            if use_ocr:
                try:
                    import pytesseract
                    ocr_text = pytesseract.image_to_string(image, lang=str(params.get("language") or "por+eng"))[:3000]
                except Exception as exc:
                    return done("leitor_png", path=str(path), width=width, height=height, mode=mode,
                                bytes=size, metadata=info, ocr_available=False,
                                note=f"OCR indisponível: {type(exc).__name__}; metadados lidos normalmente.")
        return done("leitor_png", path=str(path), width=width, height=height, mode=mode,
                    bytes=size, metadata=info, ocr_text=ocr_text, ocr_requested=bool(use_ocr))
    except ImportError:
        return failed("leitor_png", "Pillow não está instalado. Instale pillow para ler PNG.")
    except Exception as exc:
        return failed("leitor_png", f"Não foi possível ler o PNG: {type(exc).__name__}: {exc}")
