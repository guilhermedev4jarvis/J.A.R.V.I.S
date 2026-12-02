"""Small, dependency-free semantic-ish router for J.A.R.V.I.S. actions.

It ranks tool declarations from the current utterance using normalized token
coverage, phrase matches and tool-name weighting. The result is deterministic,
local, cheap, and intentionally explainable; no embedding model or network is
required. A vector/reranker can be added behind the same API later.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from typing import Any, Iterable

_TOKEN_RE = re.compile(r"[a-z0-9_]{2,}", re.I)
_STOP = frozenset({
    "a", "as", "o", "os", "um", "uma", "uns", "umas", "de", "do", "da",
    "dos", "das", "no", "na", "nos", "nas", "em", "por", "para", "com",
    "sem", "que", "qual", "quais", "me", "minha", "meu", "minhas", "meus",
    "seu", "sua", "seus", "suas", "eu", "voce", "voces", "isso", "esse",
    "essa", "este", "esta", "aqui", "agora", "favor", "please", "the", "and",
    "to", "for", "with", "from", "on", "in", "my", "me", "it", "is", "are",
})


def _plain(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(ch for ch in text if not unicodedata.combining(ch)).lower()


def _tokens(value: Any) -> list[str]:
    return [t for t in _TOKEN_RE.findall(_plain(value)) if t not in _STOP]


def _field(decl: Any, key: str, default: Any = "") -> Any:
    if isinstance(decl, dict):
        return decl.get(key, default)
    return getattr(decl, key, default)


def rank_tools(query: str, declarations: Iterable[Any], limit: int = 8) -> list[tuple[Any, float]]:
    """Return ``[(declaration, score), ...]`` sorted by relevance.

    Name tokens carry more weight than prose. Brief descriptions and parameter
    names are included, but parameter descriptions are not expanded without
    bound to keep routing cheap for hundreds of registered actions.
    """
    items = list(declarations or [])
    if not items:
        return []
    q_tokens = _tokens(query)
    if not q_tokens:
        return [(d, 0.0) for d in items[:max(1, limit)]]

    q_counts = Counter(q_tokens)
    q_set = set(q_tokens)
    scored: list[tuple[Any, float, int]] = []
    for index, decl in enumerate(items):
        name = str(_field(decl, "name", ""))
        desc = str(_field(decl, "description", ""))
        brief = str(_field(decl, "brief", ""))
        params = _field(decl, "parameters", {}) or {}
        prop_names = " ".join((params.get("properties") or {}).keys()) if isinstance(params, dict) else ""
        name_tokens = set(_tokens(name.replace("_", " ")))
        desc_tokens = set(_tokens(f"{desc} {brief} {prop_names}"))
        name_hits = q_set & name_tokens
        desc_hits = q_set & desc_tokens
        coverage = sum(q_counts[t] for t in name_hits) * 2.6
        coverage += sum(q_counts[t] for t in desc_hits) * 0.75
        exact_name = 1.8 if name and _plain(name.replace("_", " ")) in _plain(query) else 0.0
        phrase = 0.0
        q_norm = " ".join(q_tokens)
        n_norm = " ".join(_tokens(name.replace("_", " ")))
        if n_norm and n_norm in q_norm:
            phrase = 2.0
        # Light inverse-frequency penalty stops generic words dominating when
        # many descriptions repeat the same boilerplate language.
        score = coverage + exact_name + phrase
        if name_hits:
            score += min(1.5, len(name_hits) * 0.35)
        if not name_hits and len(desc_hits) == 1:
            score *= 0.8
        scored.append((decl, score, index))

    scored.sort(key=lambda row: (-row[1], row[2]))
    max_items = max(1, min(int(limit or 8), 8))
    positives = [row for row in scored if row[1] > 0.0]
    chosen = positives[:max_items] if positives else scored[:max_items]
    return [(decl, float(score)) for decl, score, _ in chosen]


def select_tools(query: str, declarations: Iterable[Any], limit: int = 8) -> list[Any]:
    """Convenience wrapper returning only the selected declarations."""
    return [decl for decl, _score in rank_tools(query, declarations, limit=limit)]


__all__ = ["rank_tools", "select_tools"]


def route_utterance(utterance: str, declarations=None, limit: int = 8):
    try:
        from core.fast_path import try_fast_path, dispatch_fast_path
        hit = try_fast_path(utterance or "")
        if hit:
            try:
                result = dispatch_fast_path(hit)
            except Exception as exc:
                result = {"error": str(exc), "match": hit}
            return {"mode": "fast_path", "result": result}
    except Exception:
        pass
    ranked = rank_tools(utterance or "", declarations or [], limit=limit)
    return {"mode": "llm_or_tools", "ranked": ranked}
