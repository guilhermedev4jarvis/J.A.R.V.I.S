"""Public TOOL: Raio-X de disco e limpeza assistida de caches seguros."""
from __future__ import annotations

import os
from core.outcome import done, failed, ask, unverified

def handler(parameters=None, **_ctx):
    p = dict(parameters or {})
    action = str(p.get("action") or "analyze").strip().lower()
    path = str(p.get("path") or p.get("drive") or "").strip()
    try:
        from actions.system import _disk_space_analyzer_impl as impl
    except Exception as e:
        return failed("disk_space_analyzer", f"impl: {e}")

    try:
        if action in ("analyze", "scan", "xray", "raio_x"):
            if not path or path.lower() in ("all", "todos", "*"):
                data = impl.analyze_all_mounted()
                return done("disk_space_analyzer", action="analyze_all", **{
                    k: (str(v) if not isinstance(v, (str, int, float, bool, list, dict, type(None))) else v)
                    for k, v in {
                        "count": data.get("count"),
                        "summary": str(data)[:2000],
                        "volumes": data.get("volumes"),
                    }.items()
                })
            # normalize drive letter
            if len(path) == 1:
                path = path.upper() + ":\\"
            elif len(path) == 2 and path[1] == ":":
                path = path.upper() + "\\"
            if not os.path.exists(path):
                return failed("disk_space_analyzer", f"Caminho inexistente: {path}")
            data = impl.analyze_path(path)
            top = data.get("top_directories") or []
            lines = [f"{x['size_gb']} GB — {x['path']}" for x in top[:8]]
            msg = "Maiores pastas:\n" + "\n".join(lines) if lines else "Varredura concluída."
            free = (data.get("volume") or {}).get("free_gb")
            if free is not None:
                msg = f"Livre: {free} GB. " + msg
            return done(
                "disk_space_analyzer",
                message=msg,
                spoken=msg[:240],
                root=data.get("root"),
                volume=data.get("volume"),
                top_directories=top,
                top_files=data.get("top_files"),
                safe_cleanup=data.get("safe_cleanup"),
                elapsed_sec=data.get("elapsed_sec"),
            )

        if action in ("cleanup", "limpar", "clean_temps"):
            # require explicit confirm flag from HUD
            if not p.get("confirmed") and not p.get("confirm"):
                plan = impl.detect_safe_cleanup_targets(os.path.expanduser("~"))
                return ask(
                    "disk_space_analyzer",
                    f"Posso limpar caches/temps seguros (~{plan.get('reclaimable_gb', 0)} GB). Confirme no HUD.",
                    plan=plan,
                    requires_confirm=True,
                )
            try:
                from core.confirm import require_confirm
                # if confirm module expects interactive, skip when confirmed=True already
            except Exception:
                pass
            result = impl.safe_clean_temps()
            return done("disk_space_analyzer", action="cleanup", **result)

        if action in ("free", "livre", "free_space"):
            path = path or ("J:\\" if os.path.exists("J:\\") else "C:\\")
            if len(path) == 1:
                path = path.upper() + ":\\"
            vol = impl._volume_summary(path if path.endswith("\\") else path + "\\")
            return done("disk_space_analyzer", message=f"Livre em {path}: {vol.get('free_gb')} GB", volume=vol)

        return ask("disk_space_analyzer", "Use action=analyze|cleanup|free e path=C:\\|J:\\|all")
    except Exception as e:
        return failed("disk_space_analyzer", f"{type(e).__name__}: {e}")


TOOL = {
    "name": "disk_space_analyzer",
    "description": (
        "Raio-X de disco: maiores pastas/arquivos em GB, espaço livre C:/J:, "
        "detecção de caches seguros e limpeza assistida (com confirmação)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "description": "analyze|cleanup|free"},
            "path": {"type": "string", "description": "C:\\, J:\\, pasta ou all"},
            "confirmed": {"type": "boolean"},
        },
        "required": [],
    },
    "handler": handler,
    "tier": "core",
    "risk": "review",
}
