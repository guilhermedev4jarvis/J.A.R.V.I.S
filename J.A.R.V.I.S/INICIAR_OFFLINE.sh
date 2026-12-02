#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

export JARVIS_OFFLINE="${JARVIS_OFFLINE:-1}"
export JARVIS_FORCE_LOCAL="${JARVIS_FORCE_LOCAL:-1}"
export LLM_MODEL="${LLM_MODEL:-jarvis-coder}"
export OPENAI_BASE_URL="${OPENAI_BASE_URL:-http://localhost:11434/v1}"
export OLLAMA_HOST="${OLLAMA_HOST:-http://localhost:11434}"

if [[ -n "${JARVIS_DATA_DIR:-}" ]]; then
  mkdir -p "$JARVIS_DATA_DIR"
  export OLLAMA_MODELS="${OLLAMA_MODELS:-$JARVIS_DATA_DIR/ollama_models}"
  mkdir -p "$OLLAMA_MODELS"
fi

echo "============================================================"
echo " J.A.R.V.I.S. OFFLINE — model $LLM_MODEL"
echo "============================================================"

if command -v ollama >/dev/null 2>&1; then
  if ! curl -s -o /dev/null -m 2 http://127.0.0.1:11434/api/tags; then
    echo "[JARVIS] Starting ollama serve..."
    nohup ollama serve >/tmp/ollama-jarvis.log 2>&1 &
    sleep 3
  fi
fi

PYTHON_EXE=".venv/bin/python"
[[ -x "$PYTHON_EXE" ]] || PYTHON_EXE=python3
exec "$PYTHON_EXE" -m main
