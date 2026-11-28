"""Battery charge and estimated battery-health diagnostics for Windows."""
from __future__ import annotations

import html
import json
import platform
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

try:
    import psutil
    _HAS_PSUTIL = True
except ImportError:
    _HAS_PSUTIL = False


def _log(msg: str, player=None) -> None:
    print(f"[Battery] {msg}")
    if player:
        try:
            player.write_log(f"JARVIS: {msg}")
        except Exception:
            pass


def _secs_human(secs: Optional[int]) -> str:
    if secs is None or secs < 0:
        return ""
    h, rem = divmod(int(secs), 3600)
    m = rem // 60
    if h and m:
        return f"{h}h {m}min"
    if h:
        return f"{h}h"
    return f"{m} min"


def _normalise_capacity(value) -> float:
    """Parse Windows capacities (integer mWh) independently of locale."""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    digits = re.sub(r"[^0-9]", "", str(value))
    return float(digits) if digits else 0.0


def _health_result(design, full, name="") -> dict:
    design = _normalise_capacity(design)
    full = _normalise_capacity(full)
    if design <= 0 or full <= 0:
        return {"available": False, "reason": "o firmware retornou capacidades vazias ou inválidas"}
    health = max(0.0, min(100.0, full / design * 100.0))
    return {
        "available": True,
        "design_capacity_mwh": round(design),
        "full_charge_capacity_mwh": round(full),
        "health_percent": round(health, 1),
        "wear_percent": round(max(0.0, 100.0 - health), 1),
        "assessment": "boa" if health >= 85 else "desgaste moderado" if health >= 70 else "desgaste elevado",
        "battery_name": str(name or ""),
    }


def _read_health_wmi() -> dict:
    """Query Windows battery capacity classes through PowerShell/CIM."""
    if platform.system() != "Windows":
        return {"available": False, "reason": "WMI/CIM está disponível apenas no Windows"}
    ps = shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        return {"available": False, "reason": "PowerShell não encontrado"}
    script = r"""
$ErrorActionPreference = 'Stop'
try {
  $static = @(Get-CimInstance -Namespace 'root/wmi' -ClassName 'BatteryStaticData' -ErrorAction Stop)
  $full = @(Get-CimInstance -Namespace 'root/wmi' -ClassName 'BatteryFullChargedCapacity' -ErrorAction Stop)
  if ($static.Count -lt 1 -or $full.Count -lt 1) { throw 'classes de capacidade sem instâncias' }
  $s = $static | Select-Object -First 1
  $f = $full | Select-Object -First 1
  [pscustomobject]@{ design = [double]$s.DesignedCapacity; full = [double]$f.FullChargedCapacity; name = [string]$s.InstanceName } | ConvertTo-Json -Compress
} catch { [Console]::Error.WriteLine($_.Exception.Message); exit 4 }
"""
    try:
        proc = subprocess.run(
            [ps, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True, text=True, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            encoding="utf-8", errors="replace",
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            detail = (proc.stderr or "").strip().splitlines()
            return {"available": False, "reason": detail[-1][:240] if detail else "WMI não retornou dados"}
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        return _health_result(payload.get("design"), payload.get("full"), payload.get("name"))
    except subprocess.TimeoutExpired:
        return {"available": False, "reason": "consulta WMI excedeu o tempo limite"}
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return {"available": False, "reason": f"consulta WMI falhou: {exc}"}


_CAPACITY_LABELS = {
    "design": (
        r"DESIGN\s+CAPACITY", r"CAPACIDADE\s+(?:DE\s+)?PROJETO",
        r"CAPACIDADE\s+PROJETADA", r"CAPACIDADE\s+ORIGINAL",
    ),
    "full": (
        r"FULL\s+CHARGE\s+CAPACITY", r"CAPACIDADE\s+DE\s+CARGA\s+COMPLETA",
        r"CAPACIDADE\s+DE\s+CARGA\s+TOTAL", r"CAPACIDADE\s+MÁXIMA\s+DE\s+CARGA",
        r"CAPACIDADE\s+DE\s+CARGA\s+CHEIA",
    ),
}


def _capacity_after_label(text: str, labels: tuple[str, ...]) -> float:
    for label in labels:
        pattern = rf"(?:{label})\s*[:：]?\s*([0-9][0-9.,\s\u00a0]*)\s*mWh"
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            value = _normalise_capacity(match.group(1))
            if value > 0:
                return value
    return 0.0


def _read_health_battery_report() -> dict:
    """Generate and parse powercfg HTML report in English or Portuguese."""
    if platform.system() != "Windows":
        return {"available": False, "reason": "recurso disponível apenas no Windows"}
    powercfg = shutil.which("powercfg.exe") or shutil.which("powercfg")
    if not powercfg:
        return {"available": False, "reason": "powercfg não encontrado"}
    try:
        with tempfile.TemporaryDirectory(prefix="jarvis_battery_") as temp_dir:
            report_path = Path(temp_dir) / "battery-report.html"
            proc = subprocess.run(
                [powercfg, "/batteryreport", "/output", str(report_path)],
                capture_output=True, text=True, timeout=25,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                encoding="utf-8", errors="replace",
            )
            if proc.returncode != 0 or not report_path.exists():
                detail = (proc.stderr or proc.stdout or "").strip().splitlines()
                return {"available": False, "reason": detail[-1][:200] if detail else "powercfg não conseguiu gerar o relatório"}
            raw = html.unescape(report_path.read_text(encoding="utf-8", errors="replace"))
            plain = re.sub(r"</(?:td|th|tr|p|div|h[1-6])\s*>", " ", raw, flags=re.I)
            plain = re.sub(r"<[^>]+>", " ", plain, flags=re.I)
            plain = re.sub(r"\s+", " ", plain).replace("\xa0", " ")
            design = _capacity_after_label(plain, _CAPACITY_LABELS["design"])
            full = _capacity_after_label(plain, _CAPACITY_LABELS["full"])
            if not design or not full:
                return {"available": False, "reason": "relatório foi gerado, mas não contém os dois campos de capacidade reconhecidos (inglês/português)"}
            return _health_result(design, full, "Relatório de bateria do Windows")
    except subprocess.TimeoutExpired:
        return {"available": False, "reason": "geração do relatório da bateria excedeu o tempo limite"}
    except (OSError, ValueError) as exc:
        return {"available": False, "reason": f"falha ao ler relatório da bateria: {exc}"}


def _battery_health_windows() -> dict:
    """Return health estimate, preferring WMI and falling back to powercfg."""
    if platform.system() != "Windows":
        return {"available": False, "reason": "integridade detalhada disponível apenas no Windows"}
    wmi = _read_health_wmi()
    if wmi.get("available"):
        wmi["source"] = "WMI"
        return wmi
    report = _read_health_battery_report()
    if report.get("available"):
        report["source"] = "powercfg battery report"
        report["wmi_note"] = wmi.get("reason", "indisponível")
        return report
    return {"available": False, "reason": f"WMI: {wmi.get('reason', 'indisponível')}; relatório: {report.get('reason', 'indisponível')}"}


def battery_integrity_action(parameters: dict | None = None, **_ctx) -> str:
    result = _battery_health_windows()
    if not result.get("available"):
        return (
            "Não foi possível determinar a integridade da bateria: "
            + str(result.get("reason") or "dados indisponíveis")
            + ". Se o equipamento não tiver bateria ou o firmware não informar as capacidades, não será possível calcular o desgaste por software."
        )
    return (
        "Verificação de integridade da bateria concluída. "
        f"Saúde estimada: {result['health_percent']}%; desgaste estimado: {result['wear_percent']}%; "
        f"capacidade de projeto: {result['design_capacity_mwh']} mWh; "
        f"capacidade máxima atual: {result['full_charge_capacity_mwh']} mWh. "
        f"Avaliação: {result['assessment']}. Fonte: {result.get('source', 'Windows')}. "
        "É uma estimativa baseada nos dados informados pelo firmware/Windows, não um teste físico da bateria."
    )


def battery_action(parameters: dict | None = None, player=None, session_memory=None) -> str:
    if not _HAS_PSUTIL:
        return "Não foi possível ler a carga atual: instale a dependência psutil."
    try:
        bat = psutil.sensors_battery()
    except Exception as exc:
        return f"Não foi possível ler os sensores da bateria: {exc}"
    if bat is None:
        return "O Windows não disponibilizou um sensor de bateria neste computador."
    pct = float(bat.percent)
    plugged = bool(bat.power_plugged)
    secs = bat.secsleft
    time_bit = f" Tempo estimado: {_secs_human(secs)}." if secs is not None and secs > 0 else ""
    state = "conectada à energia" if plugged else "em uso"
    msg = f"Bateria em {pct:.0f}%, {state}.{time_bit}"
    _log(msg, player)
    return msg


TOOL = {
    "name": "battery",
    "description": "Informa percentual de carga, estado de alimentação e tempo estimado. Use para perguntas sobre nível de bateria, carga ou autonomia.",
    "parameters": {"type": "OBJECT", "properties": {}, "required": []},
    "handler": battery_action,
}
