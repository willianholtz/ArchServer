from __future__ import annotations

from dataclasses import dataclass, field

from archserver.core.models import ActionPlan


@dataclass
class FirewallRule:
    action: str = "accept"  # accept/drop
    proto: str = "tcp"
    port: int | None = None
    source: str | None = None
    comment: str = ""


def build_firewall_plan(rules: list[FirewallRule]) -> ActionPlan:
    return ActionPlan(
        title="Aplicar firewall (nftables)",
        description="Gera regras nftables e aplica quando confirmado.",
        requires_root=True,
    )
