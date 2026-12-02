#!/usr/bin/env python3
"""Auto-Atualizador Web Confiável -> Extrai conteúdo principal de sites e treina o C++."""
from __future__ import annotations

import html
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
INBOX_DIR = BASE_DIR / "training_inbox"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) JARVIS-AutoUpdater/2.0"

TRUSTED_DOMAINS = (
    "pt.wikipedia.org",
    "docs.python.org",
    "://cppreference.com",
    "developer.mozilla.org",
    "://microsoft.com",
    "nasa.gov",
    "bcb.gov.br",
    "ibge.gov.br",
    "gov.br",
    "://globo.com",
    "bbc.com",
    "reuters.com",
    "arxiv.org",
)


def _fetch_html(url: str, timeout: int = 12) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.read().decode(charset, errors="replace")


def _extract_main_text(raw_html: str, max_chars: int = 4500) -> str:
    # Remove scripts, styles, nav, header, footer e tags HTML
    cleaned = re.sub(r"(?is)<(script|style|nav|header|footer|aside|noscript).*?>.*?</\1>", " ", raw_html)
    paragraphs = re.findall(r"(?is)<p[^>]*>(.*?)</p>", cleaned)
    blocks = []
    for p in paragraphs:
        txt = re.sub(r"(?is)<[^>]+>", " ", p)
        txt = html.unescape(txt)
        txt = re.sub(r"\s+", " ", txt).strip()
        if len(txt) >= 60 and not txt.lower().startswith(("cookies", "política de privacidade", "aceitar")):
            blocks.append(txt)
        if sum(len(b) for b in blocks) >= max_chars:
            break
    return "\n\n".join(blocks)[:max_chars]


def _search_trusted_urls(topic: str, max_urls: int = 3) -> list[str]:
    urls: list[str] = []
    # 1. Busca direta na API da Wikipédia PT-BR
    wiki_api = (
        "https://wikipedia.org"
        + urllib.parse.quote(topic)
    )
    try:
        data = json.loads(_fetch_html(wiki_api, timeout=8))
        if isinstance(data, list) and len(data) >= 4:
            for u in data[3]:
                if u.startswith("http") and u not in urls:
                    urls.append(u)
    except Exception:
        pass

    # 2. Busca web via DuckDuckGo HTML filtrando domínios confiáveis
    ddg_url = "https://duckduckgo.com" + urllib.parse.quote(topic)
    try:
        page = _fetch_html(ddg_url, timeout=10)
        found = re.findall(r'href="(https?://[^"]+)"', page)
        for raw_u in found:
            u = urllib.parse.unquote(raw_u)
            if "uddg=" in u:
                parsed = urllib.parse.parse_qs(urllib.parse.urlparse(u).query)
                u = parsed.get("uddg", [u])[0]
            host = urllib.parse.urlparse(u).netloc.lower()
            if any(td in host for td in TRUSTED_DOMAINS) and u not in urls:
                urls.append(u)
            if len(urls) >= max_urls:
                break
    except Exception:
        pass

    return urls[:max_urls]


def auto_update_topic(topic: str, run_training: bool = True) -> dict:
    topic = (topic or "").strip()
    if not topic:
        return {"status": "error", "message": "Nenhum tópico informado para auto-atualização."}

    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    urls = _search_trusted_urls(topic, max_urls=3)
    if not urls:
        return {
            "status": "offline_or_empty",
            "topic": topic,
            "message": f"Não foi possível acessar fontes externas para '{topic}' agora (sem conexão ou bloqueio de rede).",
        }

    collected = []
    for url in urls:
        try:
            page_html = _fetch_html(url)
            content = _extract_main_text(page_html)
            if len(content) >= 100:
                collected.append(f"{topic} (Fonte: {url}): {content}")
        except Exception:
            continue

    if not collected:
        return {
            "status": "no_content",
            "topic": topic,
            "urls_checked": urls,
            "message": f"Os sites foram acessados, mas nenhum texto principal válido foi extraído para '{topic}'.",
        }

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", topic.lower())[:40]
    out_file = INBOX_DIR / f"autoupdate_{safe_name}_{stamp}.txt"
    out_file.write_text("\n\n".join(collected), encoding="utf-8")

    result = {
        "status": "success",
        "topic": topic,
        "sources": urls,
        "file_created": str(out_file),
        "blocks": len(collected),
    }

    if run_training:
        try:
            from native_brain.ai_treining import run_self_destructive_training
            train_res = run_self_destructive_training([str(out_file)])
            result["training"] = train_res
        except Exception as exc:
            result["training_error"] = str(exc)

    return result


if __name__ == "__main__":
    topics = sys.argv[1:] or ["Inteligencia artificial"]
    for t in topics:
        print(json.dumps(auto_update_topic(t, run_training=True), ensure_ascii=False, indent=2))
