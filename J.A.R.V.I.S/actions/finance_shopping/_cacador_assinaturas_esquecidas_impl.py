"""Detecta cobranças potencialmente recorrentes em extrato fornecido."""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from core.outcome import ask, done, failed

def _month(value: str) -> str | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    candidates = ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%m-%y")
    for fmt in candidates:
        try:
            return datetime.strptime(raw[:10], fmt).strftime("%Y-%m")
        except ValueError:
            pass
    # OFX DTPOSTED begins with YYYYMMDD.
    if re.match(r"^\d{8}", raw):
        try:
            return datetime.strptime(raw[:8], "%Y%m%d").strftime("%Y-%m")
        except ValueError:
            pass
    return None

def _merchant(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    text = re.sub(r"\b(\d{2,}|parcela\s*\d+|compra\s*\d+)\b", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()[:100]

def _fetch_transactions(params: dict) -> list[dict[str, Any]]:
    path = str(params.get("path") or params.get("file") or "").strip() or None
    text = str(params.get("text") or params.get("content") or "").strip() or None
    if not path and not text:
        return []
    from actions.finance_shopping import bank_statement as bs
    return bs._load_transactions(path, text)

def run(parameters=None, player=None, session_memory=None, **ctx):
    params = dict(parameters or {})
    try:
        min_months = max(2, min(12, int(params.get("min_months") or 3)))
    except (TypeError, ValueError):
        return failed("cacador_assinaturas_esquecidas", "min_months precisa ser um número entre 2 e 12.")
    try:
        txs = _fetch_transactions(params)
    except Exception as exc:
        return failed("cacador_assinaturas_esquecidas", f"Falha ao ler o extrato: {type(exc).__name__}: {exc}")
    if not txs:
        return ask("cacador_assinaturas_esquecidas", "Envie um extrato CSV/OFX/texto com data, descrição e valor (path= ou text=).")

    grouped: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for tx in txs:
        desc = _merchant(tx.get("description") or tx.get("merchant") or "")
        month = _month(tx.get("date") or tx.get("datetime") or "")
        try:
            amount = abs(float(tx.get("amount") or 0.0))
        except (TypeError, ValueError):
            continue
        category = str(tx.get("category") or "").lower()
        if not desc or not month or amount <= 0 or category in ("renda", "transferencias"):
            continue
        if any(word in desc for word in ("salario", "salário", "estorno", "reembolso", "cashback", "pix recebido")):
            continue
        grouped[desc][month].append(amount)

    recurring = []
    for merchant, months in grouped.items():
        if len(months) < min_months:
            continue
        monthly = [sum(values) for _month_key, values in sorted(months.items())]
        avg = sum(monthly) / len(monthly)
        if avg <= 0:
            continue
        # A subscription should be relatively stable, not merely frequent.
        deviations = [abs(v - avg) / avg for v in monthly]
        if max(deviations) > 0.35:
            continue
        recurring.append({
            "service": merchant, "distinct_months": len(months),
            "months": sorted(months), "monthly_average": round(avg, 2),
            "annualized_estimate": round(avg * 12, 2),
            "confidence": "potential"
        })
    recurring.sort(key=lambda row: row["annualized_estimate"], reverse=True)
    total = round(sum(row["annualized_estimate"] for row in recurring), 2)
    return done("cacador_assinaturas_esquecidas", analyzed_transactions=len(txs),
                min_distinct_months=min_months, potential_recurring=recurring,
                potential_annual_cost=total,
                note="Estimativas heurísticas: confira os lançamentos antes de concluir que são assinaturas. Nenhuma assinatura foi cancelada.")
