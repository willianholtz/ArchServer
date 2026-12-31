from __future__ import annotations

from dataclasses import dataclass

from archserver.core.models import ActionPlan


@dataclass
class DhcpConfig:
    interface: str = ""
    range_start: str = "192.168.1.100"
    range_end: str = "192.168.1.200"
    gateway: str = "192.168.1.1"
    dns: str = "1.1.1.1"
    lease: str = "12h"
    backend: str = "dnsmasq"  # or kea


def build_dhcp_plan(config: DhcpConfig) -> ActionPlan:
    return ActionPlan(
        title="Configurar DHCP",
        description="Gera configuração DHCP e (quando confirmado) aplica e ativa o serviço.",
        commands=[],
        writes=[],
        requires_root=True,
    )
