"""Geração local de documentos DOCX/PDF/TXT, sem compartilhamento implícito."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from core.outcome import done, ask, failed

_DIR = Path(__file__).resolve().parents[2] / "memory" / "documentos_gerados"
_MAX_INPUT = 12000

def _safe_stem(value: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", value.strip()).strip("._-")
    return (stem or "documento")[:48]

def _content(kind: str, details: str) -> str:
    try:
        from core.llm_client import call_llm_text
        generated = call_llm_text(
            f"Redija em português um {kind} profissional com base nas informações fornecidas.\n\n{details}",
            system="Documento formal, objetivo. Não invente dados pessoais, valores, datas ou assinaturas ausentes; use marcações [PREENCHER] quando necessário.",
            timeout=45,
        )
        return (generated or "").strip() or f"{kind.upper()}\n\n{details}"
    except Exception:
        return f"{kind.upper()}\n\n{details}\n\nDocumento gerado localmente pelo J.A.R.V.I.S. em {datetime.now().isoformat(timespec='seconds')}."

def run(parameters=None, player=None, **_ctx) -> str:
    p = dict(parameters or {})
    details = str(p.get("details") or p.get("text") or p.get("query") or p.get("topic") or "").strip()
    kind = str(p.get("name") or "documento").strip() or "documento"
    if not details:
        return ask("escritorio_documentos", "Descreva o documento que deseja gerar.")
    if len(details) > _MAX_INPUT:
        return failed("escritorio_documentos", f"O conteúdo excede o limite de {_MAX_INPUT} caracteres.")
    if len(kind) > 80:
        kind = kind[:80]
    stem = _safe_stem(kind)
    body = _content(kind[:80], details)
    if not body.strip():
        return failed("escritorio_documentos", "O gerador não retornou conteúdo.")
    try:
        _DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        files: list[str] = []
        docx_path = _DIR / f"{stem}_{stamp}.docx"
        pdf_path = _DIR / f"{stem}_{stamp}.pdf"
        try:
            from docx import Document
            doc = Document()
            doc.add_heading(kind[:80].title(), level=1)
            for para in body.splitlines():
                if para.strip():
                    doc.add_paragraph(para.strip())
            doc.save(str(docx_path))
            files.append(str(docx_path))
        except Exception:
            pass
        try:
            from fpdf import FPDF
            pdf = FPDF()
            pdf.set_auto_page_break(auto=True, margin=15)
            pdf.add_page()
            pdf.set_font("Helvetica", size=11)
            for line in body.splitlines() or [body]:
                pdf.multi_cell(0, 6, line.encode("latin-1", "replace").decode("latin-1")[:200])
            pdf.output(str(pdf_path))
            files.append(str(pdf_path))
        except Exception:
            pass
        if not files:
            txt_path = _DIR / f"{stem}_{stamp}.txt"
            txt_path.write_text(body, encoding="utf-8")
            files.append(str(txt_path))
        if player is not None:
            try:
                from actions.security._security_vision import speak_short
                speak_short("Documento salvo localmente.", player=player)
            except Exception:
                pass
        return done("escritorio_documentos", action="generate", kind=kind[:80], files=files,
                    shared_externally=False, note="O arquivo foi salvo localmente; nenhum envio por Telegram foi realizado.")
    except Exception as exc:
        return failed("escritorio_documentos", f"Falha ao salvar documento: {type(exc).__name__}: {exc}")
