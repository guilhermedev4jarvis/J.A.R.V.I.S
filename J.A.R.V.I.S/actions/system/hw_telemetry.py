"""Windows hardware telemetry — CPU (WMI/LHM), RTX 4050 nvidia-smi, RAM, disks."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from core.outcome import done, failed

_THERMAL_STATUS_OK = "ok"
_THERMAL_STATUS_WAIT = "Sensor térmico aguardando LibreHardwareMonitor"


def _run(args: list[str], timeout: int = 6) -> str:
    try:
        kw: dict[str, Any] = {"capture_output": True, "text": True, "timeout": timeout, "check": False}
        if sys.platform.startswith("win"):
            kw["creationflags"] = 0x08000000
        r = subprocess.run(args, **kw)
        return (r.stdout or r.stderr or "").strip()
    except Exception as e:
        return f"error:{type(e).__name__}"


def _cpu_temp_c() -> tuple[float | None, str]:
    """Hierarchical CPU temperature on Windows; None when unavailable (no fake numbers)."""
    if not sys.platform.startswith("win"):
        # Linux path for CI
        temps = []
        for p in Path("/sys/class/thermal").glob("thermal_zone*/temp"):
            try:
                temps.append(float(p.read_text()) / 1000.0)
            except OSError:
                pass
        if temps:
            return max(temps), _THERMAL_STATUS_OK
        return None, _THERMAL_STATUS_WAIT

    # 1) LibreHardwareMonitor / OpenHardwareMonitor WMI
    for ns in ("root\\LibreHardwareMonitor", "root\\OpenHardwareMonitor"):
        ps = (
            f"$s=Get-CimInstance -Namespace '{ns}' -ClassName Sensor -ErrorAction SilentlyContinue "
            f"| Where-Object {{ $_.SensorType -eq 'Temperature' -and ($_.Name -match 'CPU|Package|Tctl') }}; "
            f"if($s){{ ($s | Measure-Object -Property Value -Maximum).Maximum }}"
        )
        out = _run(["powershell", "-NoProfile", "-Command", ps], 8)
        if out and not out.startswith("error:"):
            try:
                val = float(out.replace(",", "."))
                if 10.0 < val < 120.0:
                    return val, _THERMAL_STATUS_OK
            except ValueError:
                pass

    # 2) MSAcpi thermal zone (often stuck at critical — filter)
    ps2 = (
        "Get-CimInstance -Namespace root\\wmi -ClassName MSAcpi_ThermalZoneTemperature "
        "-ErrorAction SilentlyContinue | ForEach-Object { [math]::Round(($_.CurrentTemperature/10)-273.15,1) }"
    )
    out2 = _run(["powershell", "-NoProfile", "-Command", ps2], 8)
    for line in (out2 or "").splitlines():
        try:
            val = float(line.strip().replace(",", "."))
            # ACPI often reports fixed nonsense; only accept plausible dynamic range
            if 20.0 < val < 105.0:
                return val, _THERMAL_STATUS_OK
        except ValueError:
            continue

    return None, _THERMAL_STATUS_WAIT


def _nvidia() -> dict:
    if not shutil.which("nvidia-smi"):
        return {}
    raw = _run([
        "nvidia-smi",
        "--query-gpu=name,temperature.gpu,utilization.gpu,power.draw,memory.used,memory.total",
        "--format=csv,noheader,nounits",
    ])
    if not raw or raw.startswith("error:"):
        return {}
    parts = [x.strip() for x in raw.split(",")]
    if len(parts) < 6:
        return {"raw": raw[:200]}
    try:
        used, total = float(parts[4]), float(parts[5]) or 6144.0
    except ValueError:
        used, total = 0.0, 6144.0
    return {
        "name": parts[0],
        "temp_c": _f(parts[1]),
        "util": _f(parts[2]),
        "power_w": _f(parts[3]),
        "vram_used_mb": used,
        "vram_total_mb": total,
        "vram_percent": round(100.0 * used / total, 1),
    }


def _f(x: str) -> float | None:
    try:
        return float(str(x).replace(",", "."))
    except ValueError:
        return None


def _emit_thermal_alerts(cpu_c: float | None, gpu_c: float | None) -> None:
    try:
        from core import event_bus
    except Exception:
        return
    try:
        if cpu_c is not None and cpu_c >= 90:
            event_bus.emit("thermal.warning", {"device": "cpu", "celsius": cpu_c, "limit": 90})
        if gpu_c is not None and gpu_c >= 85:
            event_bus.emit("thermal.warning", {"device": "gpu", "celsius": gpu_c, "limit": 85})
    except Exception:
        try:
            if hasattr(event_bus, "publish"):
                if cpu_c is not None and cpu_c >= 90:
                    event_bus.publish("thermal.warning", device="cpu", celsius=cpu_c)
                if gpu_c is not None and gpu_c >= 85:
                    event_bus.publish("thermal.warning", device="gpu", celsius=gpu_c)
        except Exception:
            pass


def collect() -> dict[str, Any]:
    out: dict[str, Any] = {
        "cpu": {},
        "gpu": {},
        "memory": {},
        "disks": [],
        "j_drive": False,
        "datacenter": {"mounted": False, "path": "J:/Jarvis_Memory"},
    }
    try:
        import psutil
        out["cpu"]["percent"] = psutil.cpu_percent(0.15)
        out["cpu"]["per_core"] = psutil.cpu_percent(0.05, percpu=True)
        f = psutil.cpu_freq()
        if f:
            out["cpu"]["mhz"] = round(f.current, 1)
            out["cpu"]["ghz"] = round(f.current / 1000.0, 2)
        vm = psutil.virtual_memory()
        out["memory"] = {
            "ram_percent": vm.percent,
            "ram_used_gb": round(vm.used / (1024**3), 2),
            "ram_total_gb": round(vm.total / (1024**3), 2),
        }
        for part in psutil.disk_partitions(all=False):
            try:
                u = psutil.disk_usage(part.mountpoint)
                out["disks"].append({
                    "device": part.device,
                    "mount": part.mountpoint,
                    "used_gb": round(u.used / (1024**3), 2),
                    "total_gb": round(u.total / (1024**3), 2),
                    "percent": u.percent,
                })
            except OSError:
                continue
    except Exception as e:
        out["cpu"]["error"] = type(e).__name__

    temp, status = _cpu_temp_c()
    out["cpu"]["temp_c"] = temp
    out["cpu"]["thermal_status"] = status

    gpu = _nvidia()
    out["gpu"] = gpu
    _emit_thermal_alerts(temp, gpu.get("temp_c") if isinstance(gpu.get("temp_c"), (int, float)) else None)

    j = Path("J:/")
    out["j_drive"] = j.exists() if sys.platform.startswith("win") else False
    if out["j_drive"]:
        try:
            u = __import__("psutil").disk_usage("J:/")
            out["datacenter"] = {
                "mounted": True,
                "path": "J:/Jarvis_Memory",
                "used_gb": round(u.used / (1024**3), 2),
                "total_gb": round(u.total / (1024**3), 2),
                "percent": u.percent,
                "status": "ONLINE",
            }
        except Exception:
            out["datacenter"] = {"mounted": True, "path": "J:/Jarvis_Memory", "status": "ONLINE"}
    else:
        out["datacenter"] = {
            "mounted": False,
            "path": "J:/Jarvis_Memory",
            "status": "DESCONECTADO — FALLBACK LOCAL",
        }
    return out


def handler(parameters=None, **_ctx):
    try:
        data = collect()
        g = data.get("gpu") or {}
        return done(
            "hw_telemetry",
            cpu_percent=data.get("cpu", {}).get("percent"),
            cpu_temp=data.get("cpu", {}).get("temp_c"),
            thermal_status=data.get("cpu", {}).get("thermal_status"),
            ram_percent=(data.get("memory") or {}).get("ram_percent"),
            gpu_temp=g.get("temp_c"),
            gpu_util=g.get("util"),
            vram=f"{g.get('vram_used_mb', '?')}/{g.get('vram_total_mb', 6144)}",
            j_drive=data.get("j_drive"),
            datacenter_status=(data.get("datacenter") or {}).get("status"),
            snapshot=str(data)[:1200],
        )
    except Exception as e:
        return failed("hw_telemetry", f"{type(e).__name__}: {e}")


TOOL = {
    "name": "hw_telemetry",
    "description": "Telemetria Windows: CPU i7-12H (WMI/LHM), RTX 4050 nvidia-smi, RAM, discos C: e J:.",
    "parameters": {"type": "object", "properties": {}, "required": []},
    "handler": handler,
    "tier": "core",
    "risk": "safe",
}
