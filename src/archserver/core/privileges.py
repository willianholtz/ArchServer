from __future__ import annotations

from dataclasses import dataclass

from archserver.core.system import is_root, which


READ_ONLY_ACTIONS = {
    "view_status",
    "view_config",
    "list_interfaces",
    "list_dependencies",
    "diagnose",
    "preview_plan",
}

ADMIN_ACTIONS = {
    "write_config",
    "install_packages",
    "service_control",
    "apply_firewall",
    "apply_network",
}


@dataclass
class PrivilegeStatus:
    is_root: bool
    has_pkexec: bool
    can_elevate: bool
    detail: str


def get_privilege_status() -> PrivilegeStatus:
    root = is_root()
    has_pkexec = which("pkexec") is not None
    return PrivilegeStatus(
        is_root=root,
        has_pkexec=has_pkexec,
        can_elevate=(root or has_pkexec),
        detail="root ativo" if root else ("pkexec disponível" if has_pkexec else "sem pkexec; execução administrativa indisponível"),
    )


def action_requires_root(action: str) -> bool:
    if action in READ_ONLY_ACTIONS:
        return False
    if action in ADMIN_ACTIONS:
        return True
    # default safe: require root for unknown actions
    return True
