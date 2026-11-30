"""Action para controlar o monitoramento contínuo de tela (OBS-Mode) e replay de 30s."""
from __future__ import annotations

from typing import Any, Optional
from core.outcome import done, failed


def _select_screen_region_gui() -> Optional[dict[str, int]]:
    """Abre um seletor visual de tela (arrastar retângulo) estilo OBS."""
    try:
        import tkinter as tk
    except ImportError:
        return None

    coords: dict[str, int] = {}
    root = tk.Tk()
    root.attributes("-fullscreen", True)
    root.attributes("-topmost", True)
    root.attributes("-alpha", 0.30)
    root.configure(bg="black")
    root.config(cursor="cross")

    canvas = tk.Canvas(root, cursor="cross", bg="black", highlightthickness=0)
    canvas.pack(fill=tk.BOTH, expand=True)
    rect = None
    start_x = 0
    start_y = 0

    def on_press(event: Any) -> None:
        nonlocal start_x, start_y, rect
        start_x, start_y = event.x, event.y
        rect = canvas.create_rectangle(
            start_x, start_y, start_x, start_y, outline="#00ffcc", width=3
        )

    def on_drag(event: Any) -> None:
        if rect is not None:
            canvas.coords(rect, start_x, start_y, event.x, event.y)

    def on_release(event: Any) -> None:
        x1, x2 = sorted([start_x, event.x])
        y1, y2 = sorted([start_y, event.y])
        if (x2 - x1) > 20 and (y2 - y1) > 20:
            coords["left"] = int(x1)
            coords["top"] = int(y1)
            coords["width"] = int(x2 - x1)
            coords["height"] = int(y2 - y1)
        root.destroy()

    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<ButtonRelease-1>", on_release)
    root.bind("<Escape>", lambda _e: root.destroy())
    root.mainloop()
    return coords if coords else None


def screen_stream_control(
    parameters: Optional[dict[str, Any]] = None,
    player: Any = None,
    session_memory: Any = None,
) -> str:
    from core.continuous_screen_stream import screen_stream

    params = parameters or {}
    action = str(params.get("action") or "status").strip().lower()

    if action == "replay":
        try:
            seconds_ago = float(params.get("seconds_ago", 10.0))
            count = int(params.get("count", 3))
        except (TypeError, ValueError):
            seconds_ago, count = 10.0, 3

        ok, msg = screen_stream.inject_past_frames_to_live(seconds_ago=seconds_ago, count=count)
        if not ok:
            return failed("screen_stream_control", msg)
        return done(
            "screen_stream_control",
            note=f"{msg} Aguarde os frames anexados chegarem para responder ao usuário.",
        )

    if action == "select_region":
        region = _select_screen_region_gui()
        if not region:
            return failed("screen_stream_control", "selecao_cancelada_ou_muito_pequena")
        screen_stream.save_config(region=region, enabled=True)
        screen_stream.start()
        return done("screen_stream_control", note=f"regiao_selecionada={region}")

    if action == "full_screen":
        screen_stream.save_config(region=None, enabled=True)
        screen_stream.start()
        return done("screen_stream_control", note="monitorando_tela_inteira")

    if action == "pause":
        screen_stream.save_config(enabled=False)
        return done("screen_stream_control", note="monitoramento_continuo_pausado")

    if action == "resume":
        screen_stream.save_config(enabled=True)
        screen_stream.start()
        return done("screen_stream_control", note="monitoramento_continuo_retomado")

    if action == "set_fps":
        try:
            fps = float(params.get("fps", 1.0))
        except (TypeError, ValueError):
            return failed("screen_stream_control", "fps_invalido")
        fps = max(0.2, min(5.0, fps))
        screen_stream.save_config(fps=fps)
        return done("screen_stream_control", note=f"fps_atualizado={fps}")

    buf_len = len(screen_stream.frame_buffer)
    return done("screen_stream_control", note=f"frames_em_buffer={buf_len}/30 config={screen_stream.config}")


TOOL = {
    "name": "screen_stream_control",
    "description": (
        "Controla o monitoramento contínuo de tela (OBS-Mode) e o buffer de replay dos últimos 30 segundos. "
        "Use action='replay' com 'seconds_ago' quando o usuário perguntar o que estava na tela há alguns segundos atrás (até 30s). "
        "Use 'select_region' para recortar uma área, 'full_screen' para tela cheia, 'pause', 'resume' ou 'set_fps'."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["replay", "status", "select_region", "full_screen", "pause", "resume", "set_fps"],
                "description": "Operação desejada no stream contínuo ou replay de 30s.",
            },
            "seconds_ago": {
                "type": "NUMBER",
                "description": "Quantos segundos atrás buscar no buffer (ex: 5, 15, 25). Usado em action='replay'.",
            },
            "count": {
                "type": "INTEGER",
                "description": "Quantidade de frames próximos para recuperar (1 a 5, padrão 3).",
            },
            "fps": {
                "type": "NUMBER",
                "description": "Frames por segundo (entre 0.2 e 5.0). Padrão: 1.0.",
            },
        },
        "required": ["action"],
    },
    "handler": screen_stream_control,
    "risk": "safe",
}
