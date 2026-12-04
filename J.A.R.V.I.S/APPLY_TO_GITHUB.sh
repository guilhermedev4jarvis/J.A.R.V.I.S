#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
PACKAGE_ROOT="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="${1:-$PWD}"
NO_PUSH="${2:-}"

for f in main.py core/gemini.py dashboard/server.py; do
  [ -f "$PROJECT_ROOT/$f" ] || { echo "Projeto inválido: faltou $PROJECT_ROOT/$f" >&2; exit 2; }
done
mkdir -p "$PROJECT_ROOT/android"
cp "$PACKAGE_ROOT/overlay/run_android.py" "$PROJECT_ROOT/run_android.py"
cp "$PACKAGE_ROOT/overlay/android/install_termux.sh" "$PROJECT_ROOT/android/install_termux.sh"
cp "$PACKAGE_ROOT/overlay/android/apply_android_patch.py" "$PROJECT_ROOT/android/apply_android_patch.py"
cp "$PACKAGE_ROOT/overlay/android/requirements-termux.txt" "$PROJECT_ROOT/android/requirements-termux.txt"
cp "$PACKAGE_ROOT/overlay/android/README_TERMUX.md" "$PROJECT_ROOT/android/README_TERMUX.md"
cp "$PACKAGE_ROOT/overlay/ANDROID_TERMUX.md" "$PROJECT_ROOT/ANDROID_TERMUX.md"
python "$PROJECT_ROOT/android/apply_android_patch.py" "$PROJECT_ROOT"
cd "$PROJECT_ROOT"
git diff --check
git add -- run_android.py android/install_termux.sh android/apply_android_patch.py android/requirements-termux.txt android/README_TERMUX.md ANDROID_TERMUX.md core/gemini.py main.py dashboard/server.py dashboard/static/jarvis_app.html
git diff --cached --quiet && { echo 'Nenhuma alteração nova.'; exit 0; }
git commit -m 'Add Android 11 Termux runtime and Vertex Express chat support'
if [ "$NO_PUSH" = "--no-push" ]; then
  echo 'Commit local criado; push ignorado.'
else
  BRANCH="$(git branch --show-current)"
  git push -u origin "$BRANCH"
fi
