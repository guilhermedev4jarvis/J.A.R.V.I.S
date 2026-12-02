#!/usr/bin/env python3
"""Train MLP BoW intent model → native_brain/brain_model.bin (numpy only)."""
from __future__ import annotations

import json
import sys
from pathlib import Path as _P
_ROOT = _P(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
import random
import re
import sqlite3
import struct
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
NATIVE = Path(__file__).resolve().parent
OUT_BIN = NATIVE / "brain_model.bin"
MAGIC = 0x4A42524E
VERSION = 2
HIDDEN = 64
EPOCHS = 40
LR = 0.08
SEED = 42

STOP = {
    "o", "a", "os", "as", "um", "uma", "de", "da", "do", "das", "dos", "e", "ou", "em",
    "no", "na", "nos", "nas", "por", "para", "com", "sem", "que", "se", "ao", "aos",
    "pra", "pro", "me", "meu", "minha", "eu", "voce", "ele", "ela", "isso", "jarvis",
    "ei", "hey", "ola", "favor", "senhor", "sr", "please", "the", "to", "for", "with",
}

# Seed phrases per common intent (augmented + catalog)
SEED_PHRASES: dict[str, list[str]] = {
    "computer_settings:open_settings": [
        "abrir configuracoes", "abrir configurações", "open settings",
        "mostra as configuracoes", "configuracoes do windows", "painel de configuracao",
    ],
    "computer_settings:file_explorer": [
        "abrir explorer", "abrir explorador de arquivos", "abrir pasta", "file explorer",
    ],
    "computer_settings:mute": ["mutar", "silenciar", "sem som", "mute"],
    "computer_settings:unmute": ["desmutar", "ativar som", "unmute"],
    "computer_settings:volume_up": ["aumentar volume", "subir volume", "mais som"],
    "computer_settings:volume_down": ["diminuir volume", "abaixar volume", "menos som"],
    "computer_settings:brightness_up": ["aumentar brilho", "subir brilho", "mais brilho"],
    "computer_settings:brightness_down": ["diminuir brilho", "abaixar brilho", "menos brilho"],
    "computer_settings:task_manager": ["gerenciador de tarefas", "task manager", "abrir taskmgr"],
    "computer_settings:screenshot": ["tirar print", "screenshot", "captura de tela"],
    "computer_settings:lock_screen": ["bloquear pc", "bloquear tela", "lock workstation"],
    "pc_control:open_app:notepad": ["bloco de notas", "abrir notepad", "notepad"],
    "pc_control:open_app:calc": ["calculadora", "abrir calculadora"],
    "pc_control:open_app:chrome": ["abrir chrome", "abrir o navegador", "abrir google chrome"],
    "status_time": ["que horas sao", "que horas", "hora atual", "me diga as horas"],
    "switch_mode:offline": ["modo offline", "usar qwen", "modo local"],
    "switch_mode:online": ["modo online", "usar gemini", "modo nuvem"],
    "disk_space_analyzer:analyze": [
        "analise o espaco", "espaco livre", "raio x de disco", "o que ocupa mais espaco",
    ],
    "house_map:summary": ["mapa da casa", "metros quadrados", "planta da casa"],
}


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def tokenize(text: str) -> list[str]:
    return [t for t in norm(text).split() if len(t) >= 2 and t not in STOP]


def augment(phrase: str) -> list[str]:
    p = norm(phrase)
    vars_ = {p}
    prefixes = ["", "jarvis ", "ei jarvis ", "por favor ", "senhor "]
    suffixes = ["", " agora", " por favor", " senhor"]
    for pre in prefixes:
        for suf in suffixes:
            vars_.add(norm(f"{pre}{p}{suf}"))
    return list(vars_)


def load_catalog() -> dict[str, list[str]]:
    data: dict[str, list[str]] = defaultdict(list)
    for k, v in SEED_PHRASES.items():
        for ph in v:
            data[k].extend(augment(ph))
    cat = ROOT / "memory" / "knowledge_docs" / "tabela_actions_referencia.json"
    if cat.is_file():
        try:
            blob = json.loads(cat.read_text(encoding="utf-8"))
            items = blob if isinstance(blob, list) else blob.get("actions") or blob.get("tools") or []
            for it in items:
                if not isinstance(it, dict):
                    continue
                name = str(it.get("name") or it.get("action") or "").strip()
                if not name:
                    continue
                desc = str(it.get("description") or it.get("desc") or "")
                label = name if ":" in name else f"action:{name}"
                data[label].extend(augment(name.replace("_", " ")))
                if desc:
                    data[label].extend(augment(desc[:80]))
        except Exception as e:
            print("[train] catalog skip:", e)
    # episodic
    db = ROOT / "memory" / "episodic_memory.db"
    if db.is_file():
        try:
            con = sqlite3.connect(str(db))
            cur = con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
            tables = [r[0] for r in cur.fetchall()]
            for table in tables:
                try:
                    cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
                    text_cols = [c for c in cols if c.lower() in ("text", "utterance", "command", "query", "content")]
                    act_cols = [c for c in cols if c.lower() in ("action", "tool", "intent", "name")]
                    if not text_cols:
                        continue
                    qcols = text_cols[:1] + (act_cols[:1] if act_cols else [])
                    rows = con.execute(
                        f"SELECT {', '.join(qcols)} FROM {table} LIMIT 2000"
                    ).fetchall()
                    for row in rows:
                        utt = str(row[0] or "")
                        lab = str(row[1] if len(row) > 1 else "unknown")
                        if utt and lab and lab != "unknown":
                            data[lab].extend(augment(utt))
                except Exception:
                    continue
            con.close()
        except Exception as e:
            print("[train] episodic skip:", e)
    # audit jsonl
    audit = ROOT / "memory" / "audit"
    if audit.is_dir():
        for f in list(audit.glob("*.jsonl"))[:20]:
            try:
                for line in f.read_text(encoding="utf-8", errors="ignore").splitlines()[:500]:
                    try:
                        o = json.loads(line)
                    except Exception:
                        continue
                    utt = str(o.get("utterance") or o.get("text") or o.get("command") or "")
                    lab = str(o.get("action") or o.get("tool") or o.get("intent") or "")
                    if utt and lab:
                        data[lab].extend(augment(utt))
            except Exception:
                pass

    # custom_training_samples.json (absorvido pelo ai_treining.py)
    custom_file = NATIVE / "custom_training_samples.json"
    if custom_file.is_file():
        try:
            custom_entries = json.loads(custom_file.read_text(encoding="utf-8"))
            if isinstance(custom_entries, list):
                for item in custom_entries:
                    utt = str(item.get("text") or "").strip()
                    lab = str(item.get("action") or "").strip()
                    if utt and lab:
                        data[lab].extend(augment(utt))
        except Exception as e:
            print("[train] custom samples skip:", e)

    # dedupe
    return {k: sorted(set(v)) for k, v in data.items() if v}


def build_dataset(catalog: dict[str, list[str]], min_df: int = 1):
    labels = sorted(catalog.keys())
    lab2i = {l: i for i, l in enumerate(labels)}
    docs = []
    y = []
    for lab, phrases in catalog.items():
        for ph in phrases:
            toks = tokenize(ph)
            if toks:
                docs.append(toks)
                y.append(lab2i[lab])
    df = Counter(t for doc in docs for t in set(doc))
    vocab = sorted([t for t, c in df.items() if c >= min_df])[:4000]
    tok2i = {t: i for i, t in enumerate(vocab)}
    X = np.zeros((len(docs), len(vocab)), dtype=np.float32)
    for i, doc in enumerate(docs):
        for t in doc:
            j = tok2i.get(t)
            if j is not None:
                X[i, j] += 1.0
        n = np.linalg.norm(X[i])
        if n > 1e-8:
            X[i] /= n
    Y = np.array(y, dtype=np.int64)
    return vocab, labels, X, Y


def train_mlp(X, Y, n_classes, hidden=HIDDEN, epochs=EPOCHS, lr=LR):
    rng = np.random.default_rng(SEED)
    n, v = X.shape
    W1 = rng.normal(0, 0.05, (hidden, v)).astype(np.float32)
    b1 = np.zeros(hidden, dtype=np.float32)
    W2 = rng.normal(0, 0.05, (n_classes, hidden)).astype(np.float32)
    b2 = np.zeros(n_classes, dtype=np.float32)
    idx = np.arange(n)
    for ep in range(epochs):
        rng.shuffle(idx)
        total_loss = 0.0
        correct = 0
        for i in idx:
            x = X[i]
            y = int(Y[i])
            z1 = W1 @ x + b1
            h = np.maximum(z1, 0)
            logits = W2 @ h + b2
            logits -= logits.max()
            exp = np.exp(logits)
            p = exp / exp.sum()
            total_loss += -np.log(max(p[y], 1e-9))
            pred = int(p.argmax())
            if pred == y:
                correct += 1
            # backprop
            dlogits = p
            dlogits[y] -= 1.0
            dW2 = np.outer(dlogits, h)
            db2 = dlogits
            dh = W2.T @ dlogits
            dz1 = dh * (z1 > 0)
            dW1 = np.outer(dz1, x)
            db1 = dz1
            W2 -= lr * dW2
            b2 -= lr * db2
            W1 -= lr * dW1
            b1 -= lr * db1
        if (ep + 1) % 10 == 0 or ep == 0:
            acc = correct / max(n, 1)
            print(f"  epoch {ep+1:3d}  loss={total_loss/n:.4f}  acc={acc:.3f}")
    return W1, b1, W2, b2


def save_bin(path: Path, vocab, labels, W1, b1, W2, b2):
    V, C, H = len(vocab), len(labels), W1.shape[0]
    with open(path, "wb") as f:
        f.write(struct.pack("<II", MAGIC, VERSION))
        f.write(struct.pack("<iii", V, C, H))
        for tok in vocab:
            b = tok.encode("utf-8")[:128]
            f.write(struct.pack("<H", len(b)))
            f.write(b)
        for lab in labels:
            b = lab.encode("utf-8")[:256]
            f.write(struct.pack("<H", len(b)))
            f.write(b)
        f.write(W1.astype(np.float32).tobytes())
        f.write(b1.astype(np.float32).tobytes())
        f.write(W2.astype(np.float32).tobytes())
        f.write(b2.astype(np.float32).tobytes())
        # v2: tiny AE defaults (8->4->8)
        ae_W1 = (np.random.randn(4, 8) * 0.05).astype(np.float32)
        ae_b1 = np.zeros(4, dtype=np.float32)
        ae_W2 = (np.random.randn(8, 4) * 0.05).astype(np.float32)
        ae_b2 = np.zeros(8, dtype=np.float32)
        thr = np.float32(0.35)
        f.write(ae_W1.tobytes()); f.write(ae_b1.tobytes())
        f.write(ae_W2.tobytes()); f.write(ae_b2.tobytes())
        f.write(struct.pack("<f", float(thr)))
    print(f"[train] wrote {path}  V={V} C={C} H={H}")


def main():
    try:
        from native_brain.compile_brain import ensure_compiled
        print("[train] compile:", ensure_compiled(force=False))
    except Exception as e:
        print("[train] compile skip", e)
    random.seed(SEED)
    np.random.seed(SEED)
    print("[train] loading catalog + history...")
    cat = load_catalog()
    print(f"[train] {len(cat)} intents, {sum(len(v) for v in cat.values())} phrases")
    if not cat:
        print("[train] empty catalog — using seeds only already empty?")
        sys.exit(1)
    vocab, labels, X, Y = build_dataset(cat)
    print(f"[train] matrix {X.shape}, classes {len(labels)}")
    W1, b1, W2, b2 = train_mlp(X, Y, n_classes=len(labels))
    # quick val
    z1 = np.maximum(X @ W1.T + b1, 0)
    logits = z1 @ W2.T + b2
    pred = logits.argmax(axis=1)
    acc = (pred == Y).mean()
    print(f"[train] final train acc={acc:.3f}")
    save_bin(OUT_BIN, vocab, labels, W1, b1, W2, b2)
    # sidecar json for python fallback
    meta = {"vocab": vocab, "labels": labels, "hidden": int(W1.shape[0])}
    (NATIVE / "brain_meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print("[train] done")


if __name__ == "__main__":
    main()
