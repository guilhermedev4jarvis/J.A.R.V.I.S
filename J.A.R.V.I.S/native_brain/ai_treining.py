import csv
import json
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
INBOX_DIR = BASE_DIR / "training_inbox"
CUSTOM_DATASET_PATH = BASE_DIR / "custom_training_samples.json"
KNOWLEDGE_DB_PATH = PROJECT_ROOT / "memory" / "knowledge_base.db"
KNOWLEDGE_DOCS_DIR = PROJECT_ROOT / "memory" / "knowledge_docs"

SUPPORTED_EXTENSIONS = {".txt", ".json", ".jsonl", ".md", ".csv"}


def ensure_directories() -> None:
    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    KNOWLEDGE_DOCS_DIR.mkdir(parents=True, exist_ok=True)


def _load_existing_custom_samples() -> List[Dict[str, str]]:
    if not CUSTOM_DATASET_PATH.exists():
        return []
    try:
        data = json.loads(CUSTOM_DATASET_PATH.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
    except Exception:
        pass
    return []


def _save_custom_samples(samples: List[Dict[str, str]]) -> None:
    seen = set()
    deduped = []
    for item in samples:
        key = (item.get("text", "").strip().lower(), item.get("action", "").strip())
        if key[0] and key[1] and key not in seen:
            seen.add(key)
            deduped.append({"text": item["text"].strip(), "action": key[1]})
    CUSTOM_DATASET_PATH.write_text(
        json.dumps(deduped, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _inject_knowledge_blocks(source_name: str, blocks: List[str]) -> int:
    clean_blocks = [b.strip() for b in blocks if len(b.strip()) >= 15]
    if not clean_blocks:
        return 0

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_stem = "".join(c if c.isalnum() else "_" for c in Path(source_name).stem)
    doc_file = KNOWLEDGE_DOCS_DIR / f"learned_{safe_stem}_{timestamp}.txt"
    doc_file.write_text("\n\n".join(clean_blocks), encoding="utf-8")

    try:
        KNOWLEDGE_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(KNOWLEDGE_DB_PATH))
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS absorbed_knowledge (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT,
                content TEXT,
                created_at TEXT
            )
            """
        )
        now_iso = datetime.now().isoformat()
        for blk in clean_blocks:
            cur.execute(
                "INSERT INTO absorbed_knowledge (source, content, created_at) VALUES (?, ?, ?)",
                (source_name, blk, now_iso),
            )
        conn.commit()
        conn.close()
    except Exception:
        pass

    return len(clean_blocks)


def _parse_file(file_path: Path) -> Tuple[List[Dict[str, str]], List[str]]:
    ext = file_path.suffix.lower()
    intent_pairs: List[Dict[str, str]] = []
    knowledge_blocks: List[str] = []

    raw = file_path.read_text(encoding="utf-8", errors="replace").strip()
    if not raw:
        return intent_pairs, knowledge_blocks

    if ext == ".json":
        data = json.loads(raw)
        items = data if isinstance(data, list) else data.get("samples", data.get("data", [data]))
        for entry in items:
            if isinstance(entry, dict):
                cmd = entry.get("text") or entry.get("comando") or entry.get("input") or entry.get("pergunta")
                act = entry.get("action") or entry.get("acao") or entry.get("intent")
                fact = entry.get("fact") or entry.get("conhecimento") or entry.get("content")
                if cmd and act:
                    intent_pairs.append({"text": str(cmd), "action": str(act)})
                elif fact:
                    knowledge_blocks.append(str(fact))
                else:
                    knowledge_blocks.append(json.dumps(entry, ensure_ascii=False))
            elif isinstance(entry, str):
                knowledge_blocks.append(entry)

    elif ext == ".jsonl":
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            entry = json.loads(line)
            cmd = entry.get("text") or entry.get("comando") or entry.get("input")
            act = entry.get("action") or entry.get("acao") or entry.get("intent")
            if cmd and act:
                intent_pairs.append({"text": str(cmd), "action": str(act)})
            else:
                knowledge_blocks.append(json.dumps(entry, ensure_ascii=False))

    elif ext == ".csv":
        reader = csv.DictReader(raw.splitlines())
        for row in reader:
            cmd = row.get("text") or row.get("comando") or row.get("input")
            act = row.get("action") or row.get("acao") or row.get("intent")
            if cmd and act:
                intent_pairs.append({"text": str(cmd), "action": str(act)})
            else:
                knowledge_blocks.append(" | ".join(f"{k}: {v}" for k, v in row.items() if v))

    else:  # .txt ou .md
        for line in raw.splitlines():
            clean_line = line.strip()
            if not clean_line:
                continue
            if "=>" in clean_line:
                parts = clean_line.split("=>", 1)
                intent_pairs.append({"text": parts[0].strip(), "action": parts[1].strip()})
            else:
                knowledge_blocks.append(clean_line)

    return intent_pairs, knowledge_blocks


def _trigger_retrain_and_hot_reload() -> bool:
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    from native_brain.compile_brain import ensure_compiled

    ensure_compiled(force=False)

    try:
        from native_brain import train_brain

        if hasattr(train_brain, "train_and_export"):
            train_brain.train_and_export()
        elif hasattr(train_brain, "main"):
            train_brain.main()
    except Exception as exc:
        raise RuntimeError(f"Erro durante retreinamento neural: {exc}") from exc

    try:
        from native_brain import bridge

        if hasattr(bridge, "reload_brain"):
            return bool(bridge.reload_brain())
        if hasattr(bridge, "get_brain"):
            brain = bridge.get_brain()
            if hasattr(brain, "reload"):
                return bool(brain.reload())
    except Exception:
        pass

    return (BASE_DIR / "brain_model.bin").exists()


def run_self_destructive_training(target_paths: List[str] = None) -> Dict[str, Any]:
    ensure_directories()
    files_to_process: List[Path] = []

    if target_paths:
        for p in target_paths:
            path_obj = Path(p)
            if path_obj.is_file() and path_obj.suffix.lower() in SUPPORTED_EXTENSIONS:
                files_to_process.append(path_obj)
            elif path_obj.is_dir():
                files_to_process.extend(
                    f for f in path_obj.iterdir()
                    if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
                )
    else:
        files_to_process = [
            f for f in INBOX_DIR.iterdir()
            if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
        ]

    if not files_to_process:
        return {
            "status": "idle",
            "files_absorbed": 0,
            "message": "Nenhum arquivo novo encontrado na pasta training_inbox, senhor.",
        }

    existing_samples = _load_existing_custom_samples()
    total_intents = 0
    total_facts = 0
    processed_files: List[Path] = []

    for fpath in files_to_process:
        intents, facts = _parse_file(fpath)
        if intents:
            existing_samples.extend(intents)
            total_intents += len(intents)
        if facts:
            total_facts += _inject_knowledge_blocks(fpath.name, facts)
        processed_files.append(fpath)

    if total_intents > 0:
        _save_custom_samples(existing_samples)

    reload_ok = _trigger_retrain_and_hot_reload()
    if not reload_ok:
        return {
            "status": "error",
            "files_absorbed": 0,
            "message": "Falha ao confirmar hot-reload no núcleo C++. Os arquivos originais foram preservados por segurança.",
        }

    deleted_names: List[str] = []
    for fpath in processed_files:
        try:
            fpath.unlink()
            deleted_names.append(fpath.name)
        except OSError:
            pass

    msg = (
        f"Treinamento concluído e {len(deleted_names)} arquivo(s) absorvido(s) foram apagados, senhor. "
        f"Meu núcleo neural foi atualizado ({total_intents} comandos, {total_facts} blocos de conhecimento)."
    )
    return {
        "status": "success",
        "files_absorbed": len(deleted_names),
        "deleted_files": deleted_names,
        "intents_learned": total_intents,
        "knowledge_blocks_learned": total_facts,
        "hot_reloaded": True,
        "message": msg,
    }


if __name__ == "__main__":
    cli_targets = sys.argv[1:] if len(sys.argv) > 1 else None
    outcome = run_self_destructive_training(cli_targets)
    print(json.dumps(outcome, ensure_ascii=False, indent=2))
