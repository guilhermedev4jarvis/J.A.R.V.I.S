"""Catálogo e cache de capacidades a partir de actions/ + registry ao vivo.

Fonte única para voz, UI, Telegram e anti-recusa:
  config/capabilities_cache.json  (escrito no discover/hot-reload)
  core.action_loader.get_live_registry()
  scan em disco de actions/**/*.py
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Optional

_NAME_RE = re.compile(r'''["']name["']\s*:\s*["']([a-zA-Z_][a-zA-Z0-9_]{0,63})["']''')
_DESC_RE = re.compile(
    r'''["']description["']\s*:\s*((?:"""[\s\S]*?""")|(?:"(?:\\.|[^"\\])*")|(?:'(?:\\.|[^'\\])*'))''',
    re.M,
)
_RISK_RE = re.compile(r'''["']risk["']\s*:\s*["']([a-zA-Z_]+)["']''')

# Domínios canônicos (item 4)
DOMAIN_CANONICAL: dict[str, str] = {
    "code": "programacao",
    "programacao": "programacao",
    "desktop": "desktop_control",
    "files": "file_manager",
    "system": "system_monitor",
    "home": "smart_home",
    "smarthome": "smart_home",
}


def project_root() -> Path:
    here = Path(__file__).resolve().parent
    for p in [here, *here.parents]:
        if (p / "actions").is_dir() and (p / "core").is_dir():
            return p
    return here.parent


def actions_dir() -> Path:
    return project_root() / "actions"


def cache_path() -> Path:
    return project_root() / "config" / "capabilities_cache.json"


@dataclass
class Capability:
    name: str
    description: str = ""
    category: str = "misc"
    path: str = ""
    risk: str = "review"
    source: str = "disk"  # disk | registry | cache


@dataclass
class Catalog:
    items: list[Capability] = field(default_factory=list)
    generated_at: float = 0.0

    def by_category(self) -> dict[str, list[Capability]]:
        out: dict[str, list[Capability]] = {}
        for c in self.items:
            out.setdefault(c.category or "misc", []).append(c)
        for k in out:
            out[k].sort(key=lambda x: x.name)
        return out

    def names(self) -> set[str]:
        return {c.name for c in self.items}

    def summary(self, max_per_category: int = 12, max_desc: int = 100) -> str:
        lines: list[str] = []
        cats = self.by_category()
        for cat in sorted(cats):
            lines.append(f"[{cat}]")
            for c in cats[cat][:max_per_category]:
                desc = " ".join((c.description or "").split())[:max_desc]
                risk = f" ·{c.risk}" if c.risk and c.risk != "review" else ""
                lines.append(f"  - {c.name}{risk}" + (f": {desc}" if desc else ""))
            extra = len(cats[cat]) - max_per_category
            if extra > 0:
                lines.append(f"  … +{extra} outras")
        lines.append(f"\nTotal: {len(self.items)} tools em {len(cats)} categorias.")
        return "\n".join(lines)

    def flat_list(self, filter_q: str = "", max_desc: int = 150) -> str:
        fq = (filter_q or "").strip().lower()
        lines = []
        for c in sorted(self.items, key=lambda x: (x.category, x.name)):
            blob = f"{c.name} {c.description} {c.category}".lower()
            if fq and fq not in blob:
                continue
            desc = " ".join((c.description or "").split())[:max_desc]
            lines.append(f"- {c.name}: {desc}" if desc else f"- {c.name}")
        return "\n".join(lines) if lines else "(nenhuma tool correspondente)"

    def to_json(self) -> dict:
        return {
            "generated_at": self.generated_at or time.time(),
            "count": len(self.items),
            "items": [asdict(c) for c in self.items],
            "domains": dict(DOMAIN_CANONICAL),
        }


def _strip_str_literal(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith('"""') and raw.endswith('"""'):
        return raw[3:-3].strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    return raw


def _category_from_path(rel: Path) -> str:
    parts = rel.parts
    if len(parts) >= 2:
        return parts[0]
    return "root"


def scan_actions_disk(root: Path | None = None) -> list[Capability]:
    base = (root or actions_dir()).resolve()
    if not base.is_dir():
        return []
    found: dict[str, Capability] = {}
    for py in sorted(base.rglob("*.py")):
        if py.name.startswith("_") or py.name == "__init__.py":
            continue
        try:
            text = py.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if "TOOL" not in text:
            continue
        m = _NAME_RE.search(text)
        if not m:
            continue
        name = m.group(1)
        desc = ""
        dm = _DESC_RE.search(text)
        if dm:
            try:
                desc = _strip_str_literal(dm.group(1))
            except Exception:
                desc = ""
        risk = "review"
        rm = _RISK_RE.search(text)
        if rm:
            risk = rm.group(1).lower()
        rel = py.relative_to(base)
        found[name] = Capability(
            name=name,
            description=desc,
            category=_category_from_path(rel),
            path=str(rel).replace("\\", "/"),
            risk=risk,
            source="disk",
        )
    return list(found.values())


def scan_registry() -> list[Capability]:
    try:
        from core.action_loader import get_live_registry, get_tool_declarations
    except Exception:
        return []
    reg = None
    try:
        reg = get_live_registry()
    except Exception:
        reg = None
    out: list[Capability] = []
    if reg is not None and hasattr(reg, "list_for_ui"):
        for row in reg.list_for_ui():
            out.append(Capability(
                name=row["name"],
                description=row.get("description") or "",
                category="registry",
                path=row.get("file") or "",
                risk=row.get("risk") or "review",
                source="registry",
            ))
        return out
    for d in get_tool_declarations() or []:
        if not isinstance(d, dict) or not d.get("name"):
            continue
        out.append(Capability(
            name=str(d["name"]),
            description=str(d.get("description") or ""),
            category="registry",
            risk=str(d.get("risk") or "review"),
            source="registry",
        ))
    return out


def build_catalog(prefer_registry: bool = True) -> Catalog:
    by_name: dict[str, Capability] = {}
    for c in scan_actions_disk():
        by_name[c.name] = c
    if prefer_registry:
        for c in scan_registry():
            if c.name in by_name:
                prev = by_name[c.name]
                by_name[c.name] = Capability(
                    name=c.name,
                    description=c.description or prev.description,
                    category=prev.category if prev.category not in ("misc", "registry") else c.category,
                    path=prev.path or c.path,
                    risk=c.risk or prev.risk,
                    source="registry",
                )
            else:
                by_name[c.name] = c
    items = sorted(by_name.values(), key=lambda x: (x.category, x.name))
    return Catalog(items=items, generated_at=time.time())


def write_cache(catalog: Catalog | None = None) -> Path:
    cat = catalog or build_catalog(prefer_registry=True)
    path = cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cat.to_json(), ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def write_cache_from_registry(registry: Any) -> Path:
    items: list[Capability] = []
    disk = {c.name: c for c in scan_actions_disk()}
    if hasattr(registry, "list_for_ui"):
        for row in registry.list_for_ui():
            prev = disk.get(row["name"])
            items.append(Capability(
                name=row["name"],
                description=row.get("description") or (prev.description if prev else ""),
                category=(prev.category if prev else "registry"),
                path=row.get("file") or (prev.path if prev else ""),
                risk=row.get("risk") or "review",
                source="registry",
            ))
    else:
        items = list(disk.values())
    cat = Catalog(items=sorted(items, key=lambda x: (x.category, x.name)), generated_at=time.time())
    return write_cache(cat)


def read_cache() -> Catalog | None:
    path = cache_path()
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    items = []
    for raw in data.get("items") or []:
        if not isinstance(raw, dict) or not raw.get("name"):
            continue
        items.append(Capability(
            name=str(raw["name"]),
            description=str(raw.get("description") or ""),
            category=str(raw.get("category") or "misc"),
            path=str(raw.get("path") or ""),
            risk=str(raw.get("risk") or "review"),
            source="cache",
        ))
    return Catalog(items=items, generated_at=float(data.get("generated_at") or 0))


def get_catalog(use_cache: bool = True) -> Catalog:
    if use_cache:
        cached = read_cache()
        if cached and cached.items:
            return cached
    cat = build_catalog(prefer_registry=True)
    try:
        write_cache(cat)
    except Exception:
        pass
    return cat


def has_capability(name: str) -> bool:
    n = (name or "").strip()
    if not n:
        return False
    try:
        from core.action_loader import resolve_tool_name, get_live_registry
        reg = get_live_registry()
        if reg is not None:
            return reg.has(n)
        n = resolve_tool_name(n)
    except Exception:
        pass
    return n in get_catalog().names()


def canonical_for_domain(domain: str) -> str:
    return DOMAIN_CANONICAL.get((domain or "").strip().lower(), "")


def main_capabilities_summary() -> str:
    return get_catalog().summary()
