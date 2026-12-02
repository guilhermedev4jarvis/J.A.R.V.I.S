"""PWA remota do J.A.R.V.I.S., acoplada à sessão principal já ativa."""
from .bridge import get_runtime, register_runtime

__all__ = ["get_runtime", "register_runtime"]
