#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
PATCH_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT="${1:-$HOME/J.A.R.V.I.S/Jarvis Clean Slate Protocol}"

if [ ! -f "$PROJECT/main.py" ]; then
  echo "[install] Projeto não encontrado em: $PROJECT"
  echo "[install] Clone o repositório ou informe o caminho correto como argumento."
  exit 2
fi

pkg update -y
pkg install -y python git termux-tools unzip openssl libffi clang rust pkg-config ffmpeg pulseaudio termux-api
python -m pip install --upgrade pip setuptools wheel
mkdir -p "$PROJECT/android"
cp "$PATCH_DIR/../run_android.py" "$PROJECT/run_android.py"
cp "$PATCH_DIR/requirements-termux.txt" "$PROJECT/android/requirements-termux.txt"
cp "$PATCH_DIR/apply_android_patch.py" "$PROJECT/android/apply_android_patch.py"
python "$PROJECT/android/apply_android_patch.py" "$PROJECT"
python -m pip install -r "$PROJECT/android/requirements-termux.txt"
python -m py_compile "$PROJECT/run_android.py" "$PROJECT/core/gemini.py" "$PROJECT/dashboard/server.py"
python -c "from dashboard.server import DashboardServer; from core.gemini import client; print('IMPORTS OK')"
mkdir -p "$PREFIX/bin"
cat > "$PREFIX/bin/jarvis" <<EOF
#!/data/data/com.termux/files/usr/bin/bash
cd "$PROJECT"
exec python run_android.py "\$@"
EOF
chmod 700 "$PREFIX/bin/jarvis"
echo
printf '[install] J.A.R.V.I.S Android configurado.\n'
printf '[install] Projeto: %s\n' "$PROJECT"
printf '[install] Atalho instalado: %s/bin/jarvis\n' "$PREFIX"
printf '[install] Para iniciar, execute: jarvis\n'
echo
