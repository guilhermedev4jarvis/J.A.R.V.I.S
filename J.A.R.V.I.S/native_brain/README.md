# Jarvis Native Brain (`jarvis_brain.dll`)

MLP BoW/TF-IDF intent classifier in C++17 — operational commands in **&lt; 2 ms** offline.

## Build (Windows)

```bat
cd native_brain
build_brain.bat
```

Requires MinGW `g++` or MSVC `cl`.

## Train

```bat
py -m pip install numpy
py native_brain/train_brain.py
```

Writes `native_brain/brain_model.bin`.
The JBRN v3 export contains unigram/bigram TF-IDF features, a trained 8-4-8
autoencoder (100 epochs; anomaly threshold at percentile 98), and IDF weights.
Training updates the model file only; `bridge.get_brain().reload()` unloads
the current native library before rebuilding/reloading when required.

## Benchmark

```python
from native_brain.bridge import get_brain
print(get_brain().benchmark("abrir configuracoes", n=2000))
# {'ok': True, 'avg_ms': 0.05, ...}
```

## Thresholds (fast_path)

| Confiança | Comportamento |
|-----------|----------------|
| ≥ 0.85 | Executa ação imediatamente |
| 0.50–0.84 | Roteia com flag `neural_confirm` |
| &lt; 0.50 | Cai para regex/LLM; log em `memory/audit/brain_low_conf.jsonl` |

## Nightly

`retrain_native_brain()` em `actions/ai_core/_engenheiro_noturno_impl.py` retreina e chama `reload()`.
