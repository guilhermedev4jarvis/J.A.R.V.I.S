"""Anti-recusa falsa: core que impede o assistente de negar capacidades existentes.

Fluxo:
  1) last_user_text + assistant_text
  2) se o texto do assistente parece recusa E o pedido casa com tools em actions/
  3) devolve um Nudge para o runtime (injetar follow-up / forçar programacao list
     / sugerir tool canônica)

Não depende de prompt estático em main/app.py.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

# Padrões de recusa em PT/EN (curtos, de alta precisão)
_REFUSAL_RE = re.compile(
    r"(?i)\b("
    r"n[aã]o\s+(posso|consigo|tenho\s+como|consigo\s+fazer|sou\s+capaz)|"
    r"fora\s+do\s+(meu\s+)?alcance|"
    r"n[aã]o\s+(est[aá]\s+)?(dispon[ií]vel|implementad[oa]|suportad[oa])|"
    r"n[aã]o\s+tenho\s+(essa\s+)?(fun[cç][aã]o|ferramenta|tool|capacidade)|"
    r"I\s+can'?t\s+(do|help\s+with)|"
    r"I\s+don'?t\s+have\s+(the\s+)?(ability|tool|capability)|"
    r"outside\s+my\s+(reach|capabilities)|"
    r"not\s+(able|available|supported)\b"
    r")",
)

_TOKEN_RE = re.compile(r"[a-zA-Zà-úÀ-Ú0-9_]{3,}")

# Stopwords PT/EN leves
_STOP = {
    "que", "para", "com", "uma", "por", "isso", "como", "mais", "menos", "muito",
    "pode", "fazer", "quero", "voce", "você", "jarvis", "senhor", "porfavor",
    "the", "and", "for", "with", "please", "just", "this", "that", "have", "from",
    "nao", "não", "sim", "agora", "aqui", "meu", "minha", "seu", "sua",
}


@dataclass
class RefusalGuardResult:
    is_refusal: bool
    blocked: bool
    matched_tools: list[str]
    message: str
    follow_up: str  # texto para injetar na sessão se blocked


def is_refusal_text(text: str) -> bool:
    t = (text or "").strip()
    if len(t) < 8:
        return False
    return bool(_REFUSAL_RE.search(t))


def _tokens(text: str) -> set[str]:
    out = set()
    for m in _TOKEN_RE.finditer((text or "").lower()):
        w = m.group(0)
        if w in _STOP or w.isdigit():
            continue
        out.add(w)
    return out


def suggest_tools(query: str, limit: int = 6) -> list[str]:
    """Fuzzy match pedido → nomes de tools (cache/registry/disk)."""
    q = (query or "").strip()
    if not q:
        return []
    try:
        from core.capabilities import get_catalog
        cat = get_catalog(use_cache=True)
    except Exception:
        return []
    q_tokens = _tokens(q)
    q_low = q.lower()
    scored: list[tuple[float, str]] = []
    for c in cat.items:
        name = c.name
        blob = f"{name} {c.description} {c.category}".lower()
        score = 0.0
        if name.lower() in q_low or name.lower().replace("_", " ") in q_low:
            score += 5.0
        # token overlap
        name_parts = set(name.lower().replace("-", "_").split("_"))
        score += 2.0 * len(q_tokens & name_parts)
        score += 1.0 * len(q_tokens & _tokens(c.description))
        if c.category and c.category.lower() in q_low:
            score += 1.5
        # domain canonical boost
        try:
            from core.capabilities import DOMAIN_CANONICAL
            for dom, canon in DOMAIN_CANONICAL.items():
                if dom in q_low and name == canon:
                    score += 3.0
        except Exception:
            pass
        if score > 0:
            scored.append((score, name))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [n for _, n in scored[: max(1, limit)]]


def match_request_to_tools(user_text: str, limit: int = 6) -> list[str]:
    return suggest_tools(user_text, limit=limit)


def guard_assistant_text(
    assistant_text: str,
    last_user_text: str = "",
    *,
    min_matches: int = 1,
) -> RefusalGuardResult:
    """Se for recusa e houver tools compatíveis, bloqueia a recusa falsa."""
    text = (assistant_text or "").strip()
    user = (last_user_text or "").strip()
    if not is_refusal_text(text):
        return RefusalGuardResult(False, False, [], "", "")

    matches = match_request_to_tools(user or text, limit=6)
    if len(matches) < min_matches:
        # ainda assim ofereça listagem
        follow = (
            "[ANTI-RECUSA] Sua resposta soou como incapacidade. "
            "Antes de concluir, chame a tool programacao com mode=list "
            "e confira a base actions/. Só então diga o que realmente falta."
        )
        return RefusalGuardResult(True, True, [], "recusa sem match; forçar list", follow)

    tools_str = ", ".join(matches[:5])
    follow = (
        f"[ANTI-RECUSA] O pedido do usuário parece coberto por: {tools_str}. "
        f"Não diga que não pode. Chame a tool adequada agora "
        f"(ou programacao mode=list se precisar confirmar). "
        f"Canônico de código/programação: programacao."
    )
    return RefusalGuardResult(
        True,
        True,
        matches,
        f"recusa falsa provável; tools={tools_str}",
        follow,
    )


def wrap_tool_missing(name: str) -> str:
    hints = suggest_tools(name, limit=5)
    if hints:
        return (
            f"Tool '{name}' não encontrada no registry. "
            f"Próximas na base actions/: {', '.join(hints)}. "
            f"Use programacao mode=list ou o nome canônico."
        )
    return (
        f"Tool '{name}' não encontrada. "
        f"Chame programacao mode=list para ler a base actions/."
    )


def on_actions_changed() -> None:
    """Chamado após hot-reload / criar skill: refresca cache."""
    try:
        from core.capabilities import write_cache, build_catalog
        write_cache(build_catalog(prefer_registry=True))
    except Exception:
        pass
