"""Read-only system health collector using optional psutil with stdlib fallback."""

import platform
import shutil
import socket
from pathlib import Path
from typing import Any, Dict


def collect_snapshot() -> Dict[str, Any]:
    """Collect minimal read-only system health metrics without sensitive user data."""
    root = Path.home().anchor or "/"
    usage = shutil.disk_usage(root)
    disk_percent = round((usage.used / usage.total) * 100, 1) if usage.total else 0.0
    disk_free_gb = round(usage.free / (1024 ** 3), 2)

    snapshot: Dict[str, Any] = {
        "online": True,
        "platform": f"{platform.system()} {platform.release()}",
        "hostname": socket.gethostname()[:48],
        "disk_percent": disk_percent,
        "disk_free_gb": disk_free_gb,
    }

    try:
        import psutil  # type: ignore

        snapshot["cpu_percent"] = round(float(psutil.cpu_percent(interval=0.1)), 1)
        snapshot["ram_percent"] = round(float(psutil.virtual_memory().percent), 1)
        battery = psutil.sensors_battery()
        if battery is not None:
            snapshot["battery_percent"] = round(float(battery.percent), 1)
            snapshot["battery_plugged"] = bool(battery.power_plugged)
    except ImportError:
        pass

    return snapshot
