import os
from typing import Optional


def prompt_master_key_if_needed(*args, **kwargs) -> Optional[str]:
    """
    No modo soberano do J.A.R.V.I.S., nenhuma janela ou input bloqueante
    é exibido durante o boot para solicitar chaves de API externas.
    """
    return os.environ.get("GEMINI_API_KEY") or None


def ensure_api_key_interactive(*args, **kwargs) -> bool:
    return False