from __future__ import annotations

from archserver.core.system import run, which


def service_status(service: str):
    if not which("systemctl"):
        return None
    return run(["systemctl", "status", service, "--no-pager", "-l"])


def service_logs(service: str, lines: int = 80):
    if not which("journalctl"):
        return None
    return run(["journalctl", "-u", service, "-n", str(lines), "--no-pager"])
