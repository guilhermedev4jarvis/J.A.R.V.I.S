#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
PATCH_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT="${1:-$HOME/J.A.R.V.I.S/Jarvis Clean Slate Protocol}"

if [ ! -f "$PROJECT/main.py" ] || [ ! -f "$PROJECT/core/gemini.py" ] || [ ! -f "$PROJECT/dashboard/server.py" ]; then
  echo "[install] Projeto incompleto em: $PROJECT" >&2
  echo "[install] Execute o INSTALL_TERMUX.sh que acompanha este pacote." >&2
  exit 2
fi

pkg update -y
pkg install -y python git termux-tools
python -m pip install --no-cache-dir --upgrade pip setuptools wheel
mkdir -p "$PROJECT/android"

copy_if_different() {
  local src="$1" dst="$2"
  if [ -e "$dst" ] && [ "$src" -ef "$dst" ]; then return 0; fi
  cp -f "$src" "$dst"
}
copy_if_different "$PATCH_DIR/../run_android.py" "$PROJECT/run_android.py"
copy_if_different "$PATCH_DIR/requirements-termux.txt" "$PROJECT/android/requirements-termux.txt"
copy_if_different "$PATCH_DIR/apply_android_patch.py" "$PROJECT/android/apply_android_patch.py"

python "$PROJECT/android/apply_android_patch.py" "$PROJECT"
python -m pip install --no-cache-dir -r "$PROJECT/android/requirements-termux.txt"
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
printf '[install] Atalho: %s/bin/jarvis\n' "$PREFIX"
printf '[install] Primeira inicialização: execute jarvis e cole a nova chave AQ. quando solicitada.\n'
printf '[install] Iniciar depois: jarvis\n'
printf '[install] Para bateria: instale separadamente Termux:API e rode pkg install termux-api.\n'
echo
