from __future__ import annotations

from dataclasses import dataclass, field

from archserver.core.models import ActionPlan


@dataclass
class SambaShare:
    name: str
    path: str
    browseable: bool = True
    read_only: bool = False
    valid_users: list[str] = field(default_factory=list)
    veto_files: list[str] = field(default_factory=list)


def build_samba_plan(shares: list[SambaShare]) -> ActionPlan:
    return ActionPlan(
        title="Configurar Samba",
        description="Gera smb.conf com compartilhamentos e vetos, valida e aplica quando confirmado.",
        requires_root=True,
    )
