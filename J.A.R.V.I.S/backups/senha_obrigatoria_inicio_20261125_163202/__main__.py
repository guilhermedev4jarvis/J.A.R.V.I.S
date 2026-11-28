"""python -m main"""
from __future__ import annotations
from core.preboot_gate import run_preboot_gate
if not run_preboot_gate():
    raise SystemExit('[PREBOOT] Acesso negado. J.A.R.V.I.S. encerrado.')
from main.lifecycle import main
if __name__ == "__main__":
    main()
