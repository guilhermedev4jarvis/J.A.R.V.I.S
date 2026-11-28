"""Entry point for ``py -m main``.

The UI is created first; startup authentication is requested from that UI.
"""
from __future__ import annotations

from main.lifecycle import main


if __name__ == "__main__":
    main()
