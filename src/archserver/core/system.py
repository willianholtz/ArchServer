from __future__ import annotations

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
