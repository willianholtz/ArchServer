from __future__ import annotations

import json
import subprocess
from dataclasses import asdict

from archserver.core.models import ActionPlan


class PrivilegeError(RuntimeError):
    pass


def run_plan_privileged(plan: ActionPlan, *, helper_path: str = "/usr/lib/archserver/archserver-root-helper.py") -> subprocess.CompletedProcess[str]:
    """Execute a plan via pkexec + helper. No changes happen unless this is called."""
    if not plan.requires_root:
        raise PrivilegeError("This plan does not require root execution.")
    payload = json.dumps(asdict(plan))
    # pkexec asks for authentication; the helper is responsible for applying the plan.
    return subprocess.run(
        ["pkexec", "python3", helper_path, "--apply"],
        input=payload,
        text=True,
        capture_output=True,
        check=False,
    )
