import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CPP_FILE = BASE_DIR / "jarvis_brain.cpp"


def get_library_path() -> Path:
    system = platform.system().lower()
    if system == "windows":
        return BASE_DIR / "jarvis_brain.dll"
    elif system == "darwin":
        return BASE_DIR / "jarvis_brain.dylib"
    return BASE_DIR / "jarvis_brain.so"


def needs_compilation(lib_path: Path) -> bool:
    if not lib_path.exists():
        return True
    if not CPP_FILE.exists():
        return False
    return CPP_FILE.stat().st_mtime > lib_path.stat().st_mtime


def _find_compiler():
    system = platform.system().lower()
    if system == "windows":
        for compiler in ("g++", "clang++", "cl"):
            found = shutil.which(compiler)
            if found:
                return compiler, found
    else:
        for compiler in ("g++", "clang++"):
            found = shutil.which(compiler)
            if found:
                return compiler, found
    return None, None


def ensure_compiled(force: bool = False) -> dict:
    lib_path = get_library_path()
    if not force and not needs_compilation(lib_path):
        return {
            "compiled": False,
            "status": "up_to_date",
            "binary": str(lib_path),
            "elapsed_ms": 0.0,
        }

    if not CPP_FILE.exists():
        raise FileNotFoundError(f"Código fonte C++ não encontrado: {CPP_FILE}")

    compiler_name, compiler_path = _find_compiler()
    if not compiler_path:
        raise RuntimeError(
            "Nenhum compilador C++ (g++, clang++ ou cl.exe) encontrado no PATH do sistema."
        )

    start = time.perf_counter()
    if compiler_name == "cl":
        cmd = [
            compiler_path,
            "/O2",
            "/std:c++17",
            "/EHsc",
            "/LD",
            str(CPP_FILE),
            f"/Fe:{lib_path}",
        ]
    else:
        cmd = [
            compiler_path,
            "-O3",
            "-std=c++17",
            "-shared",
        ]
        if platform.system().lower() == "windows":
            cmd.extend(["-static-libgcc", "-static-libstdc++"])
        else:
            cmd.append("-fPIC")
        cmd.extend([str(CPP_FILE), "-o", str(lib_path)])

    proc = subprocess.run(
        cmd,
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
        check=False,
    )
    elapsed_ms = (time.perf_counter() - start) * 1000.0

    if proc.returncode != 0 or not lib_path.exists():
        raise RuntimeError(
            f"Falha ao compilar {CPP_FILE.name} com {compiler_name}:\n"
            f"STDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
        )

    return {
        "compiled": True,
        "status": "success",
        "compiler": compiler_name,
        "binary": str(lib_path),
        "elapsed_ms": round(elapsed_ms, 2),
    }


if __name__ == "__main__":
    force_flag = "--force" in sys.argv
    result = ensure_compiled(force=force_flag)
    print(f"[J.A.R.V.I.S. C++ Build] {result}")