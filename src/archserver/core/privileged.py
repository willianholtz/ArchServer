from __future__ import annotations

import json
import os
import subprocess
from dataclasses import asdict

from archserver.core.models import ActionPlan


class PrivilegeError(RuntimeError):
    pass


INSTALLED_HELPER = "/usr/lib/archserver/archserver-root-helper.py"


def helper_path() -> str:
    """Caminho do helper privilegiado (instalado, ou do checkout em desenvolvimento)."""
    return _resolve_helper(None)


def _default_helper_path() -> str:
    # Prefer installed fixed path. Allow source-checkout path only when running from source.
    if os.path.exists(INSTALLED_HELPER):
        return INSTALLED_HELPER
    here = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    dev = os.path.join(here, "scripts", "archserver-root-helper.py")
    if os.path.exists(dev):
        return dev
    return INSTALLED_HELPER


def _resolve_helper(helper_path: str | None = None) -> str:
    # Do not accept arbitrary helper paths from callers.
    if helper_path is None:
        return _default_helper_path()
    allowed = {INSTALLED_HELPER, _default_helper_path()}
    resolved = os.path.abspath(helper_path)
    if helper_path not in allowed and resolved not in {os.path.abspath(p) for p in allowed}:
        raise PrivilegeError("Caminho de helper não permitido.")
    return helper_path


def run_plan_privileged(plan: ActionPlan, *, helper_path: str | None = None) -> subprocess.CompletedProcess[str]:
    """Execute a plan with privileges. No changes happen unless this is called."""
    if not plan.requires_root:
        raise PrivilegeError("This plan does not require root execution.")
    helper = _resolve_helper(helper_path)
    if not os.path.exists(helper):
        return subprocess.CompletedProcess(
            args=["pkexec", "python3", helper, "--apply"],
            returncode=127,
            stdout="",
            stderr=f"Helper privilegiado não encontrado: {helper}",
        )
    payload = json.dumps(asdict(plan))

    # If already root, run helper directly. Otherwise ask for password via pkexec.
    if os.geteuid() == 0:
        cmd = [helper, "--apply"]
    else:
        cmd = ["pkexec", helper, "--apply"]

    return subprocess.run(
        cmd,
        input=payload,
        text=True,
        capture_output=True,
        check=False,
    )
