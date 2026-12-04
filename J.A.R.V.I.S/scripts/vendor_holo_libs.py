"""Baixa Three.js e MediaPipe Tasks Vision (versões pinadas) para dashboard/static/holographic/vendor/,
permitindo uso sem CDN. Rode uma vez com internet:  python scripts/vendor_holo_libs.py"""
import urllib.request, pathlib
THREE, MP = "0.160.0", "0.10.14"
V = pathlib.Path(__file__).resolve().parent.parent / "dashboard/static/holographic/vendor"
J = "https://cdn.jsdelivr.net/npm"
FILES = {f"{J}/three@{THREE}/build/three.module.js": "three.module.js"}
for f in ("vision_bundle.mjs", "wasm/vision_wasm_internal.js", "wasm/vision_wasm_internal.wasm",
          "wasm/vision_wasm_nosimd_internal.js", "wasm/vision_wasm_nosimd_internal.wasm"):
    FILES[f"{J}/@mediapipe/tasks-vision@{MP}/{f}"] = f"tasks-vision/{f}"
for url, rel in FILES.items():
    dst = V / rel; dst.parent.mkdir(parents=True, exist_ok=True)
    print("baixando", rel); dst.write_bytes(urllib.request.urlopen(url, timeout=60).read())
print("ok ->", V)
