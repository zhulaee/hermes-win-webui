"""Safe aggregate host resource metrics for the WebUI VPS panel (#693).

Uses psutil for cross-platform CPU/memory/disk metrics.
"""

from __future__ import annotations

import shutil
import time
from datetime import datetime, timezone
from typing import Any

try:
    import psutil
    _HAS_PSUTIL = True
except ImportError:
    _HAS_PSUTIL = False


_CPU_SAMPLE_SECONDS = 0.05


def _checked_at() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clamp_percent(value: Any) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return 0.0
    if numeric < 0:
        numeric = 0.0
    if numeric > 100:
        numeric = 100.0
    return round(numeric, 1)


def _cpu_percent() -> float:
    """Sample aggregate CPU usage using psutil."""
    if not _HAS_PSUTIL:
        raise RuntimeError("psutil_unavailable")
    # psutil.cpu_percent with interval=None returns from last call,
    # so do a proper measurement with a short sleep
    psutil.cpu_percent(interval=_CPU_SAMPLE_SECONDS)
    return _clamp_percent(psutil.cpu_percent(interval=None))


def _memory_usage() -> dict[str, int | float]:
    if not _HAS_PSUTIL:
        raise RuntimeError("psutil_unavailable")
    mem = psutil.virtual_memory()
    total = int(mem.total)
    if total <= 0:
        raise RuntimeError("meminfo_unavailable")
    used = int(mem.used)
    return {
        "used_bytes": used,
        "total_bytes": total,
        "percent": _clamp_percent(mem.percent),
    }


def _disk_usage() -> dict[str, int | float]:
    # Use current working directory to find a valid mount point
    usage = shutil.disk_usage(".")
    total = int(usage.total)
    if total <= 0:
        raise RuntimeError("disk_unavailable")
    used = int(usage.used)
    return {
        "used_bytes": used,
        "total_bytes": total,
        "percent": _clamp_percent((used / total) * 100.0),
    }


def _safe_error(metric: str, exc: Exception) -> dict[str, str]:
    return {"metric": metric, "code": type(exc).__name__}


def build_system_health_payload() -> dict[str, Any]:
    metrics: dict[str, Any] = {"cpu": None, "memory": None, "disk": None}
    errors: list[dict[str, str]] = []

    collectors = {
        "cpu": _cpu_percent,
        "memory": _memory_usage,
        "disk": _disk_usage,
    }
    for name, collect in collectors.items():
        try:
            value = collect()
            if name == "cpu":
                metrics[name] = {"percent": _clamp_percent(value)}
            else:
                metrics[name] = {
                    "used_bytes": max(0, int(value["used_bytes"])),
                    "total_bytes": max(0, int(value["total_bytes"])),
                    "percent": _clamp_percent(value["percent"]),
                }
        except Exception as exc:
            errors.append(_safe_error(name, exc))

    available = any(metrics[name] is not None for name in metrics)
    status = "ok" if available and not errors else "partial" if available else "unavailable"
    return {
        "status": status,
        "available": available,
        "checked_at": _checked_at(),
        "cpu": metrics["cpu"],
        "memory": metrics["memory"],
        "disk": metrics["disk"],
        "errors": errors,
    }