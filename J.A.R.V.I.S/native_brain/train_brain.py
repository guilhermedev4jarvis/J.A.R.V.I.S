#!/usr/bin/env python3
"""Train MLP BoW intent model → native_brain/brain_model.bin (numpy only)."""
from __future__ import annotations

import json
import ast
import csv
import sys
from pathlib import Path as _P
_ROOT = _P(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
import random
import re
import sqlite3
import struct
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
NATIVE = Path(__file__).resolve().parent
OUT_BIN = NATIVE / "brain_model.bin"
MAGIC = 0x4A42524E
VERSION = 3
HIDDEN = 128
EPOCHS = 65
LR = 0.08
SEED = 42
AE_EPOCHS = 100
KNOWLEDGE_MAGIC = 0x4E424B4A
MAX_KNOWLEDGE_FACTS = 16384
MAX_KNOWLEDGE_BYTES = 32768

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
        "abrir arquivo", "abra um arquivo", "abrir arquivos", "abra arquivos",
    ],
    "open_cameras": [
        "abrir camera", "abrir cameras", "abrir webcam", "abra a web cam",
        "abra webcam", "ligar camera", "ver cameras", "mostrar cameras",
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


def document_features(tokens: list[str]) -> list[str]:
    features = list(tokens)
    features.extend(
        f"{tokens[i - 1]}_{tokens[i]}"
        for i in range(1, len(tokens))
        if len(tokens[i - 1]) + len(tokens[i]) + 1 <= 128
    )
    return features


def augment(phrase: str) -> list[str]:
    p = norm(phrase)
    vars_ = {p}
    prefixes = ["", "jarvis ", "ei jarvis ", "por favor ", "senhor "]
    suffixes = ["", " agora", " por favor", " senhor"]
    for pre in prefixes:
        for suf in suffixes:
            vars_.add(norm(f"{pre}{p}{suf}"))
    return list(vars_)


def _action_name_and_description(path: Path) -> tuple[str, str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
    except (OSError, SyntaxError):
        return path.stem, ""
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if not any(isinstance(target, ast.Name) and target.id == "TOOL" for target in targets):
            continue
        try:
            data = ast.literal_eval(node.value)
        except (ValueError, TypeError):
            continue
        if isinstance(data, dict):
            name = str(data.get("name") or path.stem).strip()
            description = str(data.get("description") or "").strip()
            return name, description
    return path.stem, ast.get_docstring(tree) or ""


def _action_training_phrases() -> dict[str, list[str]]:
    data: dict[str, list[str]] = defaultdict(list)
    roots = (
        "system", "productivity", "desktop", "smarthome", "web_media", "security",
    )
    for directory in roots:
        folder = ROOT / "actions" / directory
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.py")):
            if path.name.startswith("_") or path.name == "__init__.py":
                continue
            name, description = _action_name_and_description(path)
            label = f"action:{name}"
            natural_name = re.sub(r"[_-]+", " ", name).strip()
            phrases = [
                f"execute {natural_name}",
                f"abrir {natural_name}",
                f"quero usar {natural_name}",
                f"como {natural_name}",
            ]
            if description:
                plain_description = re.sub(r"\s+", " ", description)
                phrases.append(f"ajude com {natural_name}: {plain_description[:100]}")
            data[label].extend(augment(phrase) for phrase in phrases)
    return {
        label: [phrase for group in groups for phrase in group]
        for label, groups in data.items()
    }


def _paragraphs(text: str) -> list[str]:
    normalized = re.sub(r"[ \t]+", " ", text or "")
    return [
        chunk.strip()
        for chunk in re.split(r"\n\s*\n", normalized)
        if len(chunk.strip()) >= 30
    ]


def load_knowledge_facts() -> list[str]:
    facts: list[str] = []
    seen: set[str] = set()

    def add(text: str) -> None:
        for paragraph in _paragraphs(text):
            for start in range(0, len(paragraph), MAX_KNOWLEDGE_BYTES):
                part = paragraph[start : start + MAX_KNOWLEDGE_BYTES].strip()
                if len(part.encode("utf-8")) <= MAX_KNOWLEDGE_BYTES and part not in seen:
                    seen.add(part)
                    facts.append(part)
                    if len(facts) >= MAX_KNOWLEDGE_FACTS:
                        return

    document_roots = (
        ROOT / "memory" / "knowledge_docs",
        NATIVE / "training_inbox",
    )
    for docs in document_roots:
        if not docs.is_dir():
            continue
        for path in sorted(docs.rglob("*")):
            if len(facts) >= MAX_KNOWLEDGE_FACTS:
                break
            if not path.is_file() or path.suffix.lower() not in {".md", ".txt", ".json", ".jsonl", ".csv"}:
                continue
            try:
                if path.suffix.lower() == ".jsonl":
                    body = "\n\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines())
                elif path.suffix.lower() == ".csv":
                    rows = csv.reader(path.read_text(encoding="utf-8", errors="replace").splitlines())
                    body = "\n\n".join(" | ".join(row) for row in rows)
                else:
                    body = path.read_text(encoding="utf-8", errors="replace")
                add(body)
            except OSError as exc:
                print(f"[train] knowledge document skipped {path.name}: {exc}")

    db = ROOT / "memory" / "knowledge_base.db"
    if db.is_file() and len(facts) < MAX_KNOWLEDGE_FACTS:
        try:
            with sqlite3.connect(str(db)) as con:
                tables = [
                    row[0] for row in con.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                    )
                ]
                for table in tables:
                    if len(facts) >= MAX_KNOWLEDGE_FACTS:
                        break
                    quoted_table = '"' + table.replace('"', '""') + '"'
                    columns = [
                        row[1] for row in con.execute(f"PRAGMA table_info({quoted_table})")
                    ]
                    text_columns = [
                        column for column in columns
                        if column.lower() in {"text", "content", "body", "answer", "summary"}
                    ]
                    if not text_columns:
                        continue
                    select = ", ".join('"' + c.replace('"', '""') + '"' for c in text_columns)
                    for row in con.execute(f"SELECT {select} FROM {quoted_table}"):
                        add("\n\n".join(str(value) for value in row if value))
                        if len(facts) >= MAX_KNOWLEDGE_FACTS:
                            break
        except sqlite3.Error as exc:
            print(f"[train] knowledge database skipped: {exc}")
    return facts


def save_knowledge_bin(path: Path, facts: list[str]) -> None:
    with path.open("wb") as stream:
        stream.write(struct.pack("<III", KNOWLEDGE_MAGIC, 1, len(facts)))
        for fact in facts:
            encoded = fact.encode("utf-8")
            if not encoded or len(encoded) > MAX_KNOWLEDGE_BYTES:
                continue
            stream.write(struct.pack("<I", len(encoded)))
            stream.write(encoded)
    print(f"[train] knowledge facts={len(facts)} -> {path}")


def load_catalog() -> dict[str, list[str]]:
    data: dict[str, list[str]] = defaultdict(list)
    for label, phrases in _action_training_phrases().items():
        data[label].extend(phrases)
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
            features = document_features(tokenize(ph))
            if features:
                docs.append(features)
                y.append(lab2i[lab])
    df = Counter(feature for doc in docs for feature in set(doc))
    vocab = sorted(feature for feature, count in df.items() if count >= min_df)[:4000]
    tok2i = {t: i for i, t in enumerate(vocab)}
    idf = np.asarray(
        [np.log((len(docs) + 1) / (df[t] + 1)) + 1.0 for t in vocab],
        dtype=np.float32,
    )
    X = np.zeros((len(docs), len(vocab)), dtype=np.float32)
    for row, doc in enumerate(docs):
        for t in doc:
            j = tok2i.get(t)
            if j is not None:
                X[row, j] += idf[j]
        n = np.linalg.norm(X[row])
        if n > 1e-8:
            X[row] /= n
    Y = np.array(y, dtype=np.int64)
    return vocab, labels, X, Y, idf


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


def _telemetry_samples(rng, count: int):
    load = rng.uniform(0.0, 1.0, count).astype(np.float32)
    noise = lambda scale: rng.normal(0.0, scale, count).astype(np.float32)
    cpu = np.clip(0.10 + 0.55 * load + noise(0.08), 0.02, 0.95)
    ram = np.clip(0.20 + 0.45 * load + noise(0.07), 0.05, 0.95)
    net_in = np.clip(0.01 + 0.18 * load + noise(0.04), 0.0, 0.5)
    net_out = np.clip(0.01 + 0.12 * load + noise(0.03), 0.0, 0.4)
    proc = np.clip(0.08 + 0.38 * load + noise(0.06), 0.02, 0.8)
    disk = rng.uniform(0.05, 0.95, count).astype(np.float32)
    gpu = np.clip(0.02 + 0.70 * load + noise(0.10), 0.0, 1.0)
    temp = np.clip(0.25 + 0.48 * cpu + noise(0.06), 0.1, 0.95)
    return np.column_stack((cpu, ram, net_in, net_out, proc, disk, gpu, temp)).astype(np.float32)


def train_autoencoder():
    rng = np.random.default_rng(SEED + 1)
    samples = _telemetry_samples(rng, 2048)
    validation = _telemetry_samples(rng, 512)
    W1 = rng.normal(0.0, 0.08, (4, 8)).astype(np.float32)
    b1 = np.full(4, 0.1, dtype=np.float32)
    W2 = rng.normal(0.0, 0.08, (8, 4)).astype(np.float32)
    b2 = np.zeros(8, dtype=np.float32)
    params = [W1, b1, W2, b2]
    first = [np.zeros_like(p) for p in params]
    second = [np.zeros_like(p) for p in params]
    step = 0

    for _ in range(AE_EPOCHS):
        order = rng.permutation(len(samples))
        for start in range(0, len(order), 64):
            batch = samples[order[start : start + 64]]
            z1 = batch @ W1.T + b1
            hidden = np.maximum(z1, 0.0)
            output = hidden @ W2.T + b2
            grad_output = (2.0 / batch.size) * (output - batch)
            grad_W2 = grad_output.T @ hidden
            grad_b2 = grad_output.sum(axis=0)
            grad_hidden = grad_output @ W2
            grad_z1 = grad_hidden * (z1 > 0.0)
            grads = [grad_z1.T @ batch, grad_z1.sum(axis=0), grad_W2, grad_b2]
            step += 1
            for idx, (param, grad) in enumerate(zip(params, grads)):
                first[idx] = 0.9 * first[idx] + 0.1 * grad
                second[idx] = 0.999 * second[idx] + 0.001 * grad * grad
                m_hat = first[idx] / (1.0 - 0.9**step)
                v_hat = second[idx] / (1.0 - 0.999**step)
                param -= 0.01 * m_hat / (np.sqrt(v_hat) + 1e-8)

    val_hidden = np.maximum(validation @ W1.T + b1, 0.0)
    errors = np.sqrt(np.mean((val_hidden @ W2.T + b2 - validation) ** 2, axis=1))
    threshold = float(np.percentile(errors, 98))
    return W1, b1, W2, b2, np.float32(threshold)


def save_bin(path: Path, vocab, labels, W1, b1, W2, b2, ae, idf):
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
        ae_W1, ae_b1, ae_W2, ae_b2, threshold = ae
        f.write(ae_W1.astype(np.float32).tobytes())
        f.write(ae_b1.astype(np.float32).tobytes())
        f.write(ae_W2.astype(np.float32).tobytes())
        f.write(ae_b2.astype(np.float32).tobytes())
        f.write(struct.pack("<f", float(threshold)))
        f.write(idf.astype(np.float32).tobytes())
    print(f"[train] wrote {path}  V={V} C={C} H={H} idf={len(idf)}")


def main():
    random.seed(SEED)
    np.random.seed(SEED)
    print("[train] loading catalog + history...")
    cat = load_catalog()
    print(f"[train] {len(cat)} intents, {sum(len(v) for v in cat.values())} phrases")
    if not cat:
        raise ValueError("Catálogo de treino vazio; nenhum modelo foi exportado.")
    vocab, labels, X, Y, idf = build_dataset(cat)
    print(f"[train] matrix {X.shape}, classes {len(labels)}")
    W1, b1, W2, b2 = train_mlp(X, Y, n_classes=len(labels))
    # quick val
    z1 = np.maximum(X @ W1.T + b1, 0)
    logits = z1 @ W2.T + b2
    pred = logits.argmax(axis=1)
    acc = (pred == Y).mean()
    print(f"[train] final train acc={acc:.3f}")
    ae = train_autoencoder()
    print(f"[train] autoencoder epochs={AE_EPOCHS} threshold_p98={float(ae[-1]):.6f}")
    save_bin(OUT_BIN, vocab, labels, W1, b1, W2, b2, ae, idf)
    save_knowledge_bin(NATIVE / "brain_knowledge.bin", load_knowledge_facts())
    # sidecar json for python fallback
    meta = {"vocab": vocab, "labels": labels, "hidden": int(W1.shape[0])}
    (NATIVE / "brain_meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print("[train] done")


if __name__ == "__main__":
    main()
