"""Extrai texto de PDF e resume cláusulas."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from core.outcome import ask, done, failed


def _extract_pdf(path: Path, max_pages: int = 40) -> tuple[str, int]:
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path), strict=False)
        total_pages = len(reader.pages)
        return "\n".join((page.extract_text() or "") for page in reader.pages[:max_pages]), total_pages
    except Exception:
        pass
    try:
        import PyPDF2
        with open(path, "rb") as f:
            reader = PyPDF2.PdfReader(f, strict=False)
            total_pages = len(reader.pages)
            return "\n".join((p.extract_text() or "") for p in reader.pages[:max_pages]), total_pages
    except Exception:
        pass
    try:
        import fitz
        doc = fitz.open(str(path))
        total_pages = doc.page_count
        return "\n".join((doc.load_page(i).get_text() or "") for i in range(min(max_pages, total_pages))), total_pages
    except Exception:
        pass
    return "", 0


def _heuristic_summary(text: str) -> dict[str, Any]:
    money = re.findall(r"(?:R\$\s*)?\d{1,3}(?:\.\d{3})*,\d{2}", text)
    dates = re.findall(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", text)
    multa = [ln.strip() for ln in text.splitlines() if "multa" in ln.lower()][:5]
    cancel = [ln.strip() for ln in text.splitlines() if "cancel" in ln.lower() or "rescis" in ln.lower()][:5]
    return {
        "valores": money[:10],
        "datas": dates[:10],
        "clausulas_multa": multa,
        "clausulas_cancelamento": cancel,
        "excerpt": text[:800],
    }


def _llm_summary(text: str) -> str:
    prompt = (
        "Resuma o documento: partes, valores, datas, multas/cancelamento e pontos de atenção.\n"
        + text[:8000]
    )
    try:
        from core import llm_client
        for name in ("chat", "complete", "generate"):
            fn = getattr(llm_client, name, None)
            if not callable(fn):
                continue
            try:
                out = fn(prompt)
            except TypeError:
                out = fn(prompt=prompt)
            if isinstance(out, str):
                return out[:4000]
    except Exception:
        pass
    return ""


def run(parameters=None, **_ctx) -> str:
    params = dict(parameters or {})
    path_s = str(params.get("path") or params.get("file") or params.get("pdf") or "").strip()
    if not path_s:
        return ask("resumo_pdf_contrato", "Informe o caminho do PDF (path=...).")
    path = Path(path_s).expanduser()
    if not path.is_file():
        return failed("resumo_pdf_contrato", "Arquivo PDF não encontrado.")
    try:
        if path.stat().st_size > 40 * 1024 * 1024:
            return failed("resumo_pdf_contrato", "O PDF excede o limite de 40 MB.")
        if path.stat().st_size <= 0:
            return failed("resumo_pdf_contrato", "O PDF está vazio.")
    except OSError as exc:
        return failed("resumo_pdf_contrato", f"Não foi possível acessar o arquivo: {exc}")
    text, total_pages = _extract_pdf(path, max_pages=40)
    if not text.strip():
        return failed("resumo_pdf_contrato", "Não foi possível extrair texto. O PDF pode ser digitalizado; OCR não está habilitado nesta ação.", pages=total_pages)
    structured = _heuristic_summary(text)
    llm = _llm_summary(text)
    return done("resumo_pdf_contrato", file_name=path.name, pages=total_pages, pages_processed=min(total_pages, 40),
                summary=llm or structured, structured=structured,
                note="Resumo informativo automatizado; confira o documento original e procure orientação profissional para decisões jurídicas.")
