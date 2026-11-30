"""Core Live Coder: une visão de tela, CodeEngine (sandbox/auto-heal) e hot-reload."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

_log = logging.getLogger("jarvis.live_coder")


class LiveCoderEngine:
    def __init__(self) -> None:
        self._engine: Any = None
        self._ready = False

    def init_core(self) -> bool:
        """Inicializa e valida o CodeEngine no boot sem travar o sistema."""
        try:
            from core.code_engine import CodeEngine
            self._engine = CodeEngine()
            self._ready = True
            return True
        except Exception as e:
            _log.warning("CodeEngine nativo indisponível no boot: %s", e)
            self._ready = False
            return False

    def build_and_deploy_action(
        self,
        name: str,
        spec: str,
        target_dir: str = "actions/ai_core",
        use_screen_context: bool = True,
    ) -> dict[str, Any]:
        """Gera, valida em sandbox, aplica auto-heal e recarrega a action no JARVIS."""
        if not self._ready and not self.init_core():
            return {"ok": False, "error": "core.code_engine não pôde ser inicializado"}

        # Puxa o último frame da tela se o usuário estiver mostrando um código/erro
        screen_bytes = None
        if use_screen_context:
            try:
                from core.continuous_screen_stream import screen_stream
                screen_bytes = screen_stream.latest_frame_bytes
            except Exception:
                pass

        # Executa o pipeline nativo do seu CodeEngine (Architect -> Builder -> Sandbox -> AutoHealer)
        target_path = Path(target_dir) / f"{name}.py"
        try:
            if hasattr(self._engine, "forge"):
                result = self._engine.forge(
                    task=spec,
                    output_path=str(target_path),
                    image_bytes=screen_bytes,
                )
            elif hasattr(self._engine, "pipeline"):
                result = self._engine.pipeline(spec, target=str(target_path))
            else:
                return {"ok": False, "error": "Método forge/pipeline não encontrado no CodeEngine"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

        # Aciona o Hot Reload nativo do MARK LXI para a nova tool funcionar na hora
        reloaded = False
        try:
            from actions.system.hot_reload import hot_reload
            hot_reload(parameters={"action": "one", "name": name})
            reloaded = True
        except Exception as e:
            _log.debug("Hot reload opcional falhou: %s", e)

        return {
            "ok": True,
            "path": str(target_path),
            "hot_reloaded": reloaded,
            "engine_result": result,
        }


live_coder = LiveCoderEngine()
