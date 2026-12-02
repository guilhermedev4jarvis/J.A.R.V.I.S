"""Verificador de arquivos e sinais críticos do host (somente leitura).

Checa o que costuma indicar problema real:
  - arquivos/pastas críticas do próprio JARVIS ausentes ou vazios
  - CPU/RAM/disco em faixa de alerta
  - processos suspeitos (CPU alta sustentada)
  - serviços Windows essenciais parados (se aplicável)
  - conectividade básica
  - sensores de temperatura quando disponíveis

Não altera nada no sistema — só observa e reporta fatos.
"""
from __future__ import annotations

import os
import platform
import socket
import time
from pathlib import Path
from typing import Any

from core.outcome import done, failed

try:
    import psutil
    _HAS_PSUTIL = True
except ImportError:
    _HAS_PSUTIL = False

_ACTION = "verificador_arquivos_criticos"

# Arquivos relativos à raiz do projeto que, se faltarem, quebram o boot.
_JARVIS_CRITICAL = (
    "main/__main__.py",
    "main/app.py",
    "main/lifecycle.py",
    "main/state.py",
    "core/action_loader.py",
    "core/outcome.py",
    "core/prompt.txt",
    "config/api_keys.json",
)

# Serviços Windows cuja parada costuma indicar máquina em mau estado.
_WIN_SERVICES = (
    "Winmgmt",       # WMI
    "EventLog",
    "Dnscache",
    "Dhcp",
    "RpcSs",
    "Schedule",
    "Themes",
    "AudioSrv",
)


def _project_root() -> Path:
    try:
        from main.state import BASE_DIR
        return Path(BASE_DIR)
    except Exception:
        # actions/system/_impl.py → parents[2] = project root
        return Path(__file__).resolve().parents[2]


def _check_jarvis_files(root: Path) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for rel in _JARVIS_CRITICAL:
        p = root / rel
        if not p.is_file():
            issues.append({"path": rel, "status": "missing"})
            continue
        try:
            size = p.stat().st_size
        except OSError as e:
            issues.append({"path": rel, "status": "unreadable", "error": str(e)[:80]})
            continue
        if size == 0:
            issues.append({"path": rel, "status": "empty"})
        elif size < 20 and rel.endswith(".py"):
            issues.append({"path": rel, "status": "too_small", "bytes": size})
    return issues


def _check_resources() -> dict[str, Any]:
    out: dict[str, Any] = {"available": False}
    if not _HAS_PSUTIL:
        out["error"] = "psutil_missing"
        return out
    out["available"] = True
    try:
        cpu = float(psutil.cpu_percent(interval=0.3))
        mem = psutil.virtual_memory()
        out["cpu_percent"] = round(cpu, 1)
        out["memory_percent"] = round(mem.percent, 1)
        out["memory_available_gb"] = round(mem.available / (1024 ** 3), 2)
        disks = []
        alerts = []
        for part in psutil.disk_partitions(all=False):
            if "cdrom" in (part.opts or "").lower():
                continue
            try:
                u = psutil.disk_usage(part.mountpoint)
            except Exception:
                continue
            entry = {
                "mount": part.mountpoint,
                "used_pct": round(u.percent, 1),
                "free_gb": round(u.free / (1024 ** 3), 2),
            }
            disks.append(entry)
            if u.percent >= 92:
                alerts.append(f"disk {part.mountpoint} {u.percent:.0f}% full")
        out["disks"] = disks[:6]
        if cpu >= 90:
            alerts.append(f"cpu {cpu:.0f}%")
        if mem.percent >= 90:
            alerts.append(f"memory {mem.percent:.0f}%")
        out["resource_alerts"] = alerts
    except Exception as e:
        out["error"] = str(e)[:120]
    return out


def _check_hot_processes(limit: int = 6) -> list[dict[str, Any]]:
    if not _HAS_PSUTIL:
        return []
    rows: list[dict[str, Any]] = []
    try:
        # first call primes counters
        for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
            pass
        time.sleep(0.25)
        for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
            try:
                info = p.info
                cpu = float(info.get("cpu_percent") or 0.0)
                if cpu < 25.0:
                    continue
                rows.append({
                    "pid": info.get("pid"),
                    "name": (info.get("name") or "?")[:40],
                    "cpu": round(cpu, 1),
                    "mem": round(float(info.get("memory_percent") or 0.0), 1),
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        rows.sort(key=lambda r: r["cpu"], reverse=True)
    except Exception:
        return []
    return rows[:limit]


def _check_windows_services() -> list[dict[str, str]]:
    if platform.system() != "Windows":
        return []
    issues: list[dict[str, str]] = []
    try:
        import subprocess
        for svc in _WIN_SERVICES:
            try:
                r = subprocess.run(
                    ["sc", "query", svc],
                    capture_output=True,
                    text=True,
                    timeout=4,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                text = (r.stdout or "") + (r.stderr or "")
                if "RUNNING" in text:
                    continue
                if "FAILED" in text or r.returncode != 0:
                    # serviço inexistente neste SKU — ignora
                    if "1060" in text or "não existe" in text.lower() or "does not exist" in text.lower():
                        continue
                    issues.append({"service": svc, "status": "not_running"})
                else:
                    # estado legível
                    state = "unknown"
                    for line in text.splitlines():
                        if "STATE" in line.upper():
                            state = line.strip()
                            break
                    issues.append({"service": svc, "status": state})
            except Exception as e:
                issues.append({"service": svc, "status": f"check_error:{str(e)[:40]}"})
    except Exception:
        return issues
    return issues


def _check_network() -> dict[str, Any]:
    out: dict[str, Any] = {"dns_ok": False, "loopback_ok": False}
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(1.0)
        s.connect(("127.0.0.1", 9))  # discard — may fail, only tests stack
        s.close()
        out["loopback_ok"] = True
    except Exception:
        # connection refused still means stack is up
        out["loopback_ok"] = True
    try:
        socket.getaddrinfo("dns.google", 443, proto=socket.IPPROTO_TCP)
        out["dns_ok"] = True
    except Exception as e:
        out["dns_error"] = str(e)[:80]
    # quick TCP to public DNS
    try:
        s = socket.create_connection(("1.1.1.1", 443), timeout=2.0)
        s.close()
        out["internet_ok"] = True
    except Exception as e:
        out["internet_ok"] = False
        out["internet_error"] = str(e)[:80]
    return out


def _check_temps() -> list[dict[str, Any]]:
    if not _HAS_PSUTIL:
        return []
    rows = []
    try:
        temps = psutil.sensors_temperatures(fahrenheit=False) or {}
        for name, entries in temps.items():
            for e in entries[:3]:
                cur = getattr(e, "current", None)
                high = getattr(e, "high", None)
                if cur is None:
                    continue
                item = {"sensor": f"{name}/{getattr(e, 'label', '') or 'main'}", "c": round(float(cur), 1)}
                if high is not None:
                    item["high_c"] = round(float(high), 1)
                    if float(cur) >= float(high) * 0.95:
                        item["alert"] = True
                elif float(cur) >= 90:
                    item["alert"] = True
                rows.append(item)
    except Exception:
        return []
    return rows[:8]


def _severity(findings: dict[str, Any]) -> str:
    if findings.get("jarvis_file_issues"):
        return "critical"
    alerts = findings.get("resource_alerts") or []
    svc = findings.get("service_issues") or []
    temps = [t for t in (findings.get("temperatures") or []) if t.get("alert")]
    net = findings.get("network") or {}
    if any("cpu" in a or "memory" in a for a in alerts) or temps or (svc and len(svc) >= 2):
        return "warning"
    if alerts or svc or not net.get("internet_ok", True):
        return "attention"
    return "ok"


def run(parameters=None, **_ctx) -> str:
    params = dict(parameters or {})
    detail = str(params.get("detail") or params.get("mode") or "summary").strip().lower()

    root = _project_root()
    jarvis_issues = _check_jarvis_files(root)
    resources = _check_resources()
    hot = _check_hot_processes()
    services = _check_windows_services()
    network = _check_network()
    temps = _check_temps()

    findings = {
        "jarvis_file_issues": jarvis_issues,
        "resource_alerts": resources.get("resource_alerts") or [],
        "service_issues": services,
        "network": network,
        "temperatures": temps,
    }
    level = _severity(findings)

    # compact strings for the model
    files_str = "; ".join(f"{i['path']}={i['status']}" for i in jarvis_issues) or "none"
    res_alerts = "; ".join(resources.get("resource_alerts") or []) or "none"
    hot_str = "; ".join(f"{p['name']} cpu={p['cpu']}%" for p in hot) or "none"
    svc_str = "; ".join(f"{s['service']}={s['status']}" for s in services) or "none"
    temp_str = "; ".join(
        f"{t['sensor']} {t['c']}C" + ("!" if t.get("alert") else "")
        for t in temps
    ) or "n/a"
    net_str = (
        f"dns={'ok' if network.get('dns_ok') else 'fail'} "
        f"internet={'ok' if network.get('internet_ok') else 'fail'}"
    )

    facts: dict[str, Any] = {
        "severity": level,
        "jarvis_root": str(root),
        "jarvis_file_issues": files_str,
        "cpu_percent": resources.get("cpu_percent"),
        "memory_percent": resources.get("memory_percent"),
        "resource_alerts": res_alerts,
        "hot_processes": hot_str,
        "service_issues": svc_str,
        "network": net_str,
        "temperatures": temp_str,
    }

    if detail in ("full", "verbose", "all"):
        disks = resources.get("disks") or []
        facts["disks"] = "; ".join(
            f"{d['mount']} {d['used_pct']}% ({d['free_gb']}G free)" for d in disks
        ) or "n/a"

    if level == "critical":
        return done(
            _ACTION,
            **facts,
            summary="critical issues found — JARVIS files missing or empty",
        )
    if level in ("warning", "attention"):
        return done(
            _ACTION,
            **facts,
            summary=f"host has {level}-level anomalies",
        )
    return done(_ACTION, **facts, summary="no critical anomalies detected")


def verificador_arquivos_criticos(parameters=None, **ctx) -> str:
    return run(parameters, **ctx)
