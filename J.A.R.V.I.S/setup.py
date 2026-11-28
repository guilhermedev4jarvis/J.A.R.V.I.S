#!/usr/bin/env python3
"""Instalador do J.A.R.V.I.S. e metadados setuptools.

Uso:
    python setup.py                  # dependências base
    python setup.py --local          # base + voz/IA local
    python setup.py --heavy          # base + módulos pesados opcionais
    python setup.py --local --heavy  # todas as camadas Python
    python setup.py --browsers       # motores Playwright (Chromium + Firefox)
    python setup.py --all            # todas as camadas + navegadores

Para instalação de pacote:
    python -m pip install -e .
"""
from __future__ import annotations

import argparse
import platform
import subprocess
import sys
from pathlib import Path

OS = platform.system()
HERE = Path(__file__).resolve().parent
MIN_PY = (3, 11)
MAX_TESTED_PY = (3, 13)
REQ_CORE = HERE / "requirements.txt"
REQ_LOCAL = HERE / "requirements-local.txt"
REQ_HEAVY = HERE / "requirements-heavy.txt"


def _pip_install_file(req: Path) -> None:
    """Install one requirements file; abort if it is missing or pip fails."""
    if not req.is_file():
        print(f"\n[ERRO] Arquivo de dependências ausente: {req}")
        raise SystemExit(1)
    cmd = [sys.executable, "-m", "pip", "install", "-r", str(req)]
    print(f"\n[INSTALANDO] {req.name}")
    try:
        subprocess.check_call(cmd)
    except subprocess.CalledProcessError as exc:
        print(f"\n[ERRO] Falha ao instalar {req.name} (código {exc.returncode}).")
        raise SystemExit(exc.returncode) from exc


def _install_browsers() -> None:
    cmd = [sys.executable, "-m", "playwright", "install", "chromium", "firefox"]
    print("\n[INSTALANDO] Navegadores Playwright (Chromium + Firefox)")
    try:
        subprocess.check_call(cmd)
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        print("[ERRO] Não foi possível instalar os navegadores do Playwright.")
        print("Execute: python -m playwright install chromium firefox")
        code = getattr(exc, "returncode", 1) or 1
        raise SystemExit(code) from exc


def _check_python() -> None:
    version = sys.version_info[:2]
    if version < MIN_PY:
        print(f"[ERRO] Python {MIN_PY[0]}.{MIN_PY[1]} ou superior é necessário.")
        raise SystemExit(1)
    if version > MAX_TESTED_PY:
        print(
            f"[AVISO] Python {version[0]}.{version[1]} é mais recente que a faixa "
            f"estaticamente revisada (até {MAX_TESTED_PY[0]}.{MAX_TESTED_PY[1]}). "
            "Continuando, mas valide os wheels e os módulos nativos."
        )


def _check_assets() -> None:
    face_asset = HERE / "core" / "face_model.obj"
    if not face_asset.is_file():
        print("[AVISO] core/face_model.obj ausente; recursos 3D do avatar podem ser limitados.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="setup.py",
        description="Instalador do J.A.R.V.I.S. / MARK LXI",
    )
    parser.add_argument("--local", action="store_true", help="Inclui dependências de IA/voz offline")
    parser.add_argument("--heavy", action="store_true", help="Inclui módulos opcionais de maior porte")
    parser.add_argument("--browsers", action="store_true", help="Instala Chromium e Firefox do Playwright")
    parser.add_argument("--all", action="store_true", help="Ativa --local, --heavy e --browsers")
    args = parser.parse_args(argv)

    if args.all:
        args.local = args.heavy = args.browsers = True

    print("=" * 60)
    print(f" J.A.R.V.I.S. MARK LXI | {OS} | Python {sys.version.split()[0]}")
    print("=" * 60)
    _check_python()
    _check_assets()

    _pip_install_file(REQ_CORE)
    if args.local:
        _pip_install_file(REQ_LOCAL)
    if args.heavy:
        _pip_install_file(REQ_HEAVY)
    if args.browsers:
        _install_browsers()

    layers = ["base"]
    if args.local:
        layers.append("local")
    if args.heavy:
        layers.append("heavy")
    if args.browsers:
        layers.append("browsers")
    print("\n[OK] Instalação concluída. Camadas: " + " + ".join(layers))
    print("Inicie com: python -m main")
    return 0


def _read_requirements(path: Path) -> list[str]:
    """Read installable requirements, preserving PEP 508 environment markers."""
    if not path.is_file():
        return []
    requirements: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(("-r ", "--")):
            continue
        requirements.append(line)
    return requirements


def _setuptools_meta() -> None:
    try:
        from setuptools import find_packages, setup
    except ImportError as exc:
        raise SystemExit("setuptools ausente; instale com: python -m pip install setuptools") from exc

    setup(
        name="jarvis-mark-lxi",
        version="61.0.0",
        description="J.A.R.V.I.S. — MARK LXI, assistente desktop offline-first",
        author="Guilherme",
        license="CC-BY-NC-4.0",
        packages=find_packages(
            exclude=("tests", "tests.*", "backups", "backups.*", "cache", "cache.*")
        ),
        install_requires=_read_requirements(REQ_CORE),
        python_requires=">=3.11",
        entry_points={"console_scripts": ["jarvis=main.lifecycle:main"]},
        include_package_data=True,
    )


if __name__ == "__main__":
    # pip/setuptools invokes setup.py with a packaging command such as egg_info.
    # The human-facing installer uses the custom flags documented above.
    packaging_commands = {
        "egg_info", "dist_info", "bdist_wheel", "sdist", "build", "develop", "install"
    }
    if any(arg in packaging_commands for arg in sys.argv[1:]):
        _setuptools_meta()
    else:
        raise SystemExit(main())
