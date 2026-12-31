from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass
class ActionPlan:
    """A planned change. Nothing is applied until explicitly confirmed."""

    title: str
    description: str
    commands: list[list[str]] = field(default_factory=list)
    writes: list[dict[str, str]] = field(default_factory=list)
    requires_root: bool = True
    backup_paths: list[str] = field(default_factory=list)
    risk: Literal["low", "medium", "high"] = "medium"
    restore_on_failure: bool = True
    # Optional stdin payload per command (same length as commands). Use only when needed (e.g. smbpasswd -s).
    command_inputs: list[str | None] = field(default_factory=list)


@dataclass
class Dependency:
    package: str
    reason: str
    required_for: str
    kind: Literal["package", "command"] = "package"
    command: str | None = None  # optional command to check instead of package


@dataclass
class DependencyStatus:
    dependency: Dependency
    installed: bool
    detail: str = ""
