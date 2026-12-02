"""C++ anomaly score → security actions + optional Telegram/PWA alert."""
from __future__ import annotations

from typing import Any


def evaluate_and_respond(telemetry: dict[str, float] | None = None) -> dict[str, Any]:
    telemetry = telemetry or {}
    try:
        from native_brain.bridge import get_brain
        score = get_brain().anomaly(
            telemetry.get("cpu", 0),
            telemetry.get("ram", 0),
            telemetry.get("net_in", 0),
            telemetry.get("net_out", 0),
            telemetry.get("proc", 0),
            telemetry.get("disk", 0),
            telemetry.get("gpu", 0),
            telemetry.get("temp", 0),
        )
    except Exception as e:
        return {"ok": False, "error": type(e).__name__}
    out: dict[str, Any] = {"ok": True, "score": score, "alert": False}
    if score < 0.35:
        return out
    out["alert"] = True
    # best-effort security hooks
    for mod, fn in (
        ("actions.security.bloqueador_intruso_rede", "handler"),
        ("actions.security.gravador_caixa_preta", "handler"),
    ):
        try:
            m = __import__(mod, fromlist=[fn])
            h = getattr(m, fn, None)
            if callable(h):
                out[mod] = h(parameters={"reason": "anomaly", "score": score})
        except Exception as e:
            out[mod] = f"skip:{type(e).__name__}"
    try:
        from actions.web_media._telegram_commander_impl import send_message
        send_message(f"Jarvis sentinela: anomalia score={score:.3f}")
        out["telegram"] = True
    except Exception:
        out["telegram"] = False
    return out
