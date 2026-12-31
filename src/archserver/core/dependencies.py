from __future__ import annotations

from dataclasses import dataclass

from archserver.core.models import Dependency, DependencyStatus
from archserver.core.system import run, which


@dataclass
class InstallPlan:
    packages: list[str]
    command: list[str]
    requires_confirmation: bool = True
    requires_root: bool = True


def check_dependency(dep: Dependency) -> DependencyStatus:
    """Read-only check. Never installs anything."""
    if dep.kind == "command":
        cmd = dep.command or dep.package
        ok = which(cmd) is not None
        return DependencyStatus(
            dependency=dep,
            installed=ok,
            detail=f"comando '{cmd}' {'encontrado' if ok else 'não encontrado'}",
        )

    # Arch package check via pacman -Qi (read-only)
    if which("pacman") is None:
        # Fallback: check command name if provided
        if dep.command:
            ok = which(dep.command) is not None
            return DependencyStatus(dep, ok, f"pacman ausente; comando '{dep.command}' {'encontrado' if ok else 'não encontrado'}")
        return DependencyStatus(dep, False, "pacman não encontrado (não é um sistema Arch?)")

    res = run(["pacman", "-Qi", dep.package])
    ok = res.returncode == 0
    return DependencyStatus(dep, ok, "instalado" if ok else "não instalado")


def check_dependencies(deps: list[Dependency]) -> list[DependencyStatus]:
    return [check_dependency(d) for d in deps]


def missing_packages(statuses: list[DependencyStatus]) -> list[str]:
    return [s.dependency.package for s in statuses if (not s.installed and s.dependency.kind == "package")]


def build_install_plan(packages: list[str]) -> InstallPlan:
    unique = list(dict.fromkeys(packages))
    return InstallPlan(
        packages=unique,
        command=["pacman", "-S", "--needed", *unique],
        requires_confirmation=True,
        requires_root=True,
    )
