from __future__ import annotations
import os
import shutil
from pathlib import Path
from typing import Any, Optional
from core.outcome import done, failed

def _locate_target(query: str) -> Optional[Path]:
    p = Path(query).expanduser()
    if p.exists():
        return p.resolve()
    needle = query.lower().strip()
    home = Path.home()
    for folder in (Path("."), home / "Downloads", home / "Desktop", home / "Documents"):
        if not folder.is_dir():
            continue
        for item in folder.iterdir():
            if needle == item.name.lower() or needle in item.name.lower():
                return item.resolve()
    return None

def delete_file(parameters: Optional[dict[str, Any]] = None, player: Any = None, session_memory: Any = None) -> str:
    params = parameters or {}
    target_str = str(params.get("path") or params.get("file") or params.get("name") or "").strip()
    if not target_str:
        return failed("delete_file", "informe o nome ou caminho do arquivo")

    from core import owner_gate
    gate = owner_gate.OwnerGate().check(tool_name="delete_file", action=f"delete:{target_str}")
    if not gate.get("accepted"):
        return failed("delete_file", str(gate.get("detail") or "autenticacao recusada"))

    found = _locate_target(target_str)
    if not found or not found.exists():
        return failed("delete_file", f"arquivo '{target_str}' nao encontrado")
    if found in {Path.home().resolve(), Path(".").resolve(), Path("C:/Windows").resolve()}:
        return failed("delete_file", "diretorio protegido")
    try:
        if found.is_dir():
            shutil.rmtree(found)
        else:
            os.remove(found)
        return done("delete_file", note=f"arquivo_apagado={found.name}")
    except Exception as e:
        return failed("delete_file", str(e))

TOOL = {
    "name": "delete_file",
    "description": "Apaga um arquivo ou pasta especifica do computador (respeitando o modo de autenticacao Celular ou PC).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "path": {"type": "STRING", "description": "Nome ou caminho do arquivo/pasta a apagar."}
        },
        "required": ["path"],
    },
    "handler": delete_file,
    "risk": "moderate",
}
