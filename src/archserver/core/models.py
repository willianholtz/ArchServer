from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ActionPlan:
    """A planned change. Nothing is applied until explicitly confirmed."""

    title: str
    description: str
    commands: list[list[str]] = field(default_factory=list)
    writes: list[dict[str, str]] = field(default_factory=list)
    requires_root: bool = True
