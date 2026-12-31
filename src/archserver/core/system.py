from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass


@dataclass
class CmdResult:
    cmd: list[str]
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def which(name: str) -> str | None:
    return shutil.which(name)


def run(cmd: list[str], *, check: bool = False) -> CmdResult:
    proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
    result = CmdResult(cmd=cmd, returncode=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)
    if check and not result.ok:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stderr}")
    return result


def is_arch_like() -> bool:
    return which("pacman") is not None


def is_root() -> bool:
    return os.geteuid() == 0


def list_network_interfaces() -> list[dict[str, str]]:
    """List network interfaces from /sys/class/net (no root required)."""
    base = "/sys/class/net"
    items: list[dict[str, str]] = []
    if not os.path.isdir(base):
        return items
    for name in sorted(os.listdir(base)):
        if name == "lo":
            continue
        path = os.path.join(base, name)
        state = ""
        addr = ""
        try:
            with open(os.path.join(path, "operstate"), "r", encoding="utf-8") as f:
                state = f.read().strip()
        except Exception:
            pass
        try:
            with open(os.path.join(path, "address"), "r", encoding="utf-8") as f:
                addr = f.read().strip()
        except Exception:
            pass
        items.append({"name": name, "state": state, "mac": addr})
    return items
