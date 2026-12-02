# Jarvis — núcleo

```bash
py -m main
```

## Núcleo

| Pasta | Função |
|-------|--------|
| `core/` | motor, fast_path, LLM, loaders |
| `main/` | entry + loading + runtime |
| `actions/` | ferramentas |
| `ui/` | interface |
| `server/` | PWA remoto |
| `dashboard/` | HTMLs/assets |
| `providers/` | STT/TTS/LLM |
| `memory/` | persistência |
| `config/` | config |
| `voice/` | voz |
| `mcp_servers/` | MCP |
| `native_brain/` | córtex C++ (intent &lt;2ms) |

## Cérebro nativo

```bash
python native_brain/compile_brain.py   # g++/clang/cl automático
python native_brain/train_brain.py
```

Biblioteca: `native_brain/jarvis_brain.so` (Linux) ou `.dll` (Windows).
