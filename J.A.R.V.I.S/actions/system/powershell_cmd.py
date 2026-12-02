"""Action pública do PowerShell, protegida pelo gate HITL do runtime principal.

O helper privado `_powershell_cmd_impl.py` não é descoberto pelo action_loader.
Este adaptador expõe o contrato TOOL, e `JarvisLive._execute_tool` sempre pede
aprovação humana para powershell_cmd antes de converter force=True e executar.
A verificação OwnerGate existente no helper continua obrigatória para comandos
classificados como destrutivos.
"""
from __future__ import annotations

from ._powershell_cmd_impl import _LEGACY_TOOL, powershell_cmd as _execute


def powershell_cmd(parameters=None, **ctx) -> str:
    return _execute(parameters, **ctx)


TOOL = dict(_LEGACY_TOOL)
TOOL.update({
    "name": "powershell_cmd",
    "description": (
        "Executa comando PowerShell ou shell com allowlist, bloqueio estático e OwnerGate. "
        "Toda execução passa pela confirmação humana do J.A.R.V.I.S.; comandos destrutivos "
        "também exigem a verificação do proprietário. Informe command e timeout quando necessário."
    ),
    "handler": powershell_cmd,
    "risk": "destructive",
})
