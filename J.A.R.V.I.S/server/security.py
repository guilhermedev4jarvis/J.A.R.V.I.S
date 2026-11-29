"""Token de acesso remoto, armazenado apenas localmente em .env/.env.env."""
from __future__ import annotations

import hmac
import os
import secrets
from pathlib import Path


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    try:
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            raw = line.strip()
            if not raw or raw.startswith("#") or "=" not in raw:
                continue
            key, value = raw.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key:
                values[key] = value
    except OSError:
        return {}
    return values


def ensure_access_token(root: Path | None = None) -> tuple[str, bool, Path | None]:
    """Return configured token; generate and persist a strong token if absent.

    Process environment takes precedence. Existing .env wins over .env.env.
    Generated secret is never included in the patch or PWA static files.
    """
    root = root or _project_root()
    env_files = [root / ".env", root / ".env.env"]
    # The project-wide dotenv loader reads .env only. The remote service also
    # accepts .env.env, so import its non-secret runtime settings explicitly;
    # process-level environment variables always keep precedence.
    remote_settings = {
        "JARVIS_REMOTE_ENABLED", "JARVIS_REMOTE_HOST", "JARVIS_REMOTE_PORT",
        "JARVIS_WAKEWORD_MODEL_PATH", "JARVIS_WAKEWORD_THRESHOLD",
        "JARVIS_WAKEWORD_BACKEND", "JARVIS_SPEAKER_THRESHOLD",
        "JARVIS_SPEAKER_AUTH_ENABLED",
    }
    file_token = ""
    token_file: Path | None = None
    for path in env_files:
        values = _read_env_file(path)
        for key in remote_settings:
            if not os.getenv(key, "").strip() and values.get(key, "").strip():
                os.environ[key] = values[key].strip()
        if not file_token and values.get("JARVIS_ACCESS_TOKEN", "").strip():
            file_token = values["JARVIS_ACCESS_TOKEN"].strip()
            token_file = path
    value = os.getenv("JARVIS_ACCESS_TOKEN", "").strip() or file_token
    if value:
        if len(value) < 32:
            raise RuntimeError("JARVIS_ACCESS_TOKEN precisa ter pelo menos 32 caracteres.")
        if not os.getenv("JARVIS_ACCESS_TOKEN", "").strip():
            os.environ["JARVIS_ACCESS_TOKEN"] = value
        return value, False, token_file

    token = secrets.token_urlsafe(48)
    target = next((p for p in env_files if p.is_file()), env_files[0])
    target.parent.mkdir(parents=True, exist_ok=True)
    prefix = ""
    if target.is_file():
        prefix = target.read_text(encoding="utf-8-sig")
        if prefix and not prefix.endswith("\n"):
            prefix += "\n"
        # Replace empty placeholder, if any.
        lines = prefix.splitlines()
        replaced = False
        for i, line in enumerate(lines):
            if line.strip().startswith("JARVIS_ACCESS_TOKEN="):
                lines[i] = f"JARVIS_ACCESS_TOKEN={token}"
                replaced = True
        if replaced:
            prefix = "\n".join(lines) + "\n"
        else:
            prefix += "\n# Token privado para a PWA remota do J.A.R.V.I.S.\n"
            prefix += f"JARVIS_ACCESS_TOKEN={token}\n"
    else:
        prefix = (
            "# Segredos locais do J.A.R.V.I.S. — não compartilhar nem versionar.\n"
            f"JARVIS_ACCESS_TOKEN={token}\n"
        )
    target.write_text(prefix, encoding="utf-8")
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    os.environ["JARVIS_ACCESS_TOKEN"] = token
    return token, True, target


def token_matches(candidate: str, expected: str) -> bool:
    return bool(candidate and expected and hmac.compare_digest(str(candidate), str(expected)))
