from __future__ import annotations

from archserver.core.dependencies import InstallPlan, build_install_plan, check_dependencies, missing_packages
from archserver.core.models import Dependency


def plan_missing_packages(deps: list[Dependency]) -> InstallPlan | None:
    """Read-only: returns an install plan if packages are missing. Never executes."""
    statuses = check_dependencies(deps)
    missing = missing_packages(statuses)
    if not missing:
        return None
    return build_install_plan(missing)


def format_install_plan(plan: InstallPlan) -> str:
    pkgs = " ".join(plan.packages)
    return (
        "Pacotes a instalar (somente com confirmação):\n"
        f"- {pkgs}\n\n"
        "Comando (requer root):\n"
        f"- {' '.join(plan.command)}"
    )
