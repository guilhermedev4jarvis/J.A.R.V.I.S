import os
import platform
import shutil
import subprocess
import sys
import time
import uuid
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


def lib_path() -> Path:
    return get_library_path()


def needs_compilation(lib_path: Path) -> bool:
    if not lib_path.exists():
        return True
    if not CPP_FILE.exists():
        return False
    return CPP_FILE.stat().st_mtime > lib_path.stat().st_mtime


def needs_rebuild() -> bool:
    return needs_compilation(get_library_path())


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

    temp_path = lib_path.with_name(f"{lib_path.stem}.{uuid.uuid4().hex}.tmp{lib_path.suffix}")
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
            f"/Fo:{temp_path.with_suffix('.obj')}",
            str(CPP_FILE),
            f"/Fe:{temp_path}",
        ]
    else:
        cmd = [
            compiler_path,
            "-O3",
            "-std=c++17",
            "-shared",
        ]
        if platform.system().lower() == "windows":
            cmd.extend(["-static", "-static-libgcc", "-static-libstdc++"])
        else:
            cmd.append("-fPIC")
        cmd.extend([str(CPP_FILE), "-o", str(temp_path)])

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(BASE_DIR),
            capture_output=True,
            text=True,
            check=False,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000.0

        if proc.returncode != 0 or not temp_path.exists():
            raise RuntimeError(
                f"Falha ao compilar {CPP_FILE.name} com {compiler_name}:\n"
                f"STDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
            )
        try:
            temp_path.replace(lib_path)
        except PermissionError as exc:
            message = f"Não foi possível substituir o binário nativo {lib_path}."
            if platform.system().lower() == "windows":
                message += " Descarregue a DLL antes do build."
            raise PermissionError(message) from exc
    finally:
        temp_path.unlink(missing_ok=True)
        if compiler_name == "cl":
            temp_path.with_suffix(".obj").unlink(missing_ok=True)
            temp_path.with_suffix(".lib").unlink(missing_ok=True)
            temp_path.with_suffix(".exp").unlink(missing_ok=True)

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