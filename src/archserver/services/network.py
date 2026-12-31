from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass

from archserver.core.models import ActionPlan, Dependency
from archserver.services.dhcp import DNSMASQ_CONF_PATH


DEPENDENCIES = [
    Dependency(
        package="iproute2",
        reason="Fornece o comando ip (interfaces, rotas, endereços).",
        required_for="Rede",
        kind="command",
        command="ip",
    ),
    Dependency(
        package="networkmanager",
        reason="Gerenciador de rede comum no desktop Arch (opcional, detectado se presente).",
        required_for="Rede",
        kind="command",
        command="nmcli",
    ),
]


@dataclass
class NetworkPlanInput:
    interface: str
    manager: str
    connection: str = ""
    # IPv4
    ipv4_mode: str = "dhcp"  # dhcp/static/manual(keep)
    ipv4_address: str = ""
    ipv4_prefix: str = "24"
    ipv4_gateway: str = ""
    ipv4_dns1: str = ""
    ipv4_dns2: str = ""
    # IPv6
    ipv6_mode: str = "auto"  # auto/static/ignore/manual
    ipv6_address: str = ""
    ipv6_prefix: str = "64"
    ipv6_gateway: str = ""
    ipv6_dns1: str = ""
    ipv6_dns2: str = ""


@dataclass
class ValidationResult:
    ok: bool
    errors: list[str]
    warnings: list[str]


def detect_dhcp_server_conflict(interface: str) -> str | None:
    """Read-only: warn if DHCP server config exists for same interface."""
    if not interface or not os.path.exists(DNSMASQ_CONF_PATH):
        return None
    try:
        text = open(DNSMASQ_CONF_PATH, "r", encoding="utf-8", errors="replace").read()
    except Exception:
        return None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("interface=") and line.split("=", 1)[1].strip() == interface:
            return f"A interface {interface} está configurada como servidor DHCP (dnsmasq/ArchServer). Configurar cliente DHCP/estático aqui pode conflitar."
    return None


def _valid_ipv4(addr: str) -> bool:
    try:
        ipaddress.IPv4Address(addr.strip())
        return True
    except Exception:
        return False


def _valid_ipv6(addr: str) -> bool:
    try:
        ipaddress.IPv6Address(addr.strip())
        return True
    except Exception:
        return False


def _valid_prefix(prefix: str, family: int) -> bool:
    try:
        p = int(prefix.strip())
        return (0 <= p <= 32) if family == 4 else (0 <= p <= 128)
    except Exception:
        return False


def validate_network_plan(data: NetworkPlanInput) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []

    if not data.interface.strip():
        errors.append("Selecione uma interface.")
    if data.manager in {"desconhecido/manual", "não identificado", ""}:
        errors.append("Gerenciador da interface não identificado com segurança. Aplicação bloqueada para evitar conflito.")
    elif data.manager not in {"NetworkManager", "systemd-networkd", "não gerenciado (NetworkManager)"}:
        warnings.append(f"Gerenciador '{data.manager}' não suportado para aplicação automática; somente prévia/diagnóstico.")

    # IPv4
    if data.ipv4_mode == "static":
        if not _valid_ipv4(data.ipv4_address):
            errors.append("Endereço IPv4 inválido.")
        if not _valid_prefix(data.ipv4_prefix, 4):
            errors.append("Prefixo IPv4 inválido (0-32).")
        if data.ipv4_gateway and not _valid_ipv4(data.ipv4_gateway):
            errors.append("Gateway IPv4 inválido.")
        if data.ipv4_dns1 and not _valid_ipv4(data.ipv4_dns1):
            errors.append("DNS primário IPv4 inválido.")
        if data.ipv4_dns2 and not _valid_ipv4(data.ipv4_dns2):
            errors.append("DNS secundário IPv4 inválido.")
        if _valid_ipv4(data.ipv4_address) and _valid_prefix(data.ipv4_prefix, 4):
            try:
                net = ipaddress.IPv4Interface(f"{data.ipv4_address.strip()}/{data.ipv4_prefix.strip()}")
                if data.ipv4_gateway and _valid_ipv4(data.ipv4_gateway):
                    gw = ipaddress.IPv4Address(data.ipv4_gateway.strip())
                    if gw not in net.network:
                        errors.append("Gateway IPv4 não está na sub-rede do endereço informado.")
                    if gw == net.ip:
                        errors.append("Gateway IPv4 não pode ser igual ao IP da interface.")
            except Exception as e:
                errors.append(f"Configuração IPv4 inválida: {e}")
    elif data.ipv4_mode == "dhcp":
        pass
    elif data.ipv4_mode == "manual":
        pass
    else:
        errors.append("Modo IPv4 inválido.")

    # IPv6
    if data.ipv6_mode == "static":
        if not _valid_ipv6(data.ipv6_address):
            errors.append("Endereço IPv6 inválido.")
        if not _valid_prefix(data.ipv6_prefix, 6):
            errors.append("Prefixo IPv6 inválido (0-128).")
        if data.ipv6_gateway and not _valid_ipv6(data.ipv6_gateway):
            errors.append("Gateway IPv6 inválido.")
        if data.ipv6_dns1 and not _valid_ipv6(data.ipv6_dns1):
            errors.append("DNS primário IPv6 inválido.")
        if data.ipv6_dns2 and not _valid_ipv6(data.ipv6_dns2):
            errors.append("DNS secundário IPv6 inválido.")
        if _valid_ipv6(data.ipv6_address) and _valid_prefix(data.ipv6_prefix, 6):
            try:
                net = ipaddress.IPv6Interface(f"{data.ipv6_address.strip()}/{data.ipv6_prefix.strip()}")
                if data.ipv6_gateway and _valid_ipv6(data.ipv6_gateway):
                    gw = ipaddress.IPv6Address(data.ipv6_gateway.strip())
                    if gw not in net.network and not gw.is_link_local:
                        warnings.append("Gateway IPv6 não está na mesma sub-rede (pode ser link-local/roteado; verifique).")
            except Exception as e:
                errors.append(f"Configuração IPv6 inválida: {e}")
    elif data.ipv6_mode in {"auto", "ignore", "manual"}:
        pass
    else:
        errors.append("Modo IPv6 inválido.")

    conflict = detect_dhcp_server_conflict(data.interface)
    if conflict:
        warnings.append(conflict)
        if data.ipv4_mode == "dhcp":
            warnings.append("Conflito: cliente DHCP nesta interface conflita com DHCP servidor local na mesma interface.")

    if data.manager == "NetworkManager" and not data.connection:
        warnings.append("Nenhum perfil/conexão NetworkManager identificado para a interface. A aplicação pode exigir seleção de conexão/perfil.")
        errors.append("Conexão NetworkManager não identificada para esta interface (aplicação bloqueada por segurança).")

    if data.manager == "systemd-networkd":
        warnings.append("systemd-networkd detectado: aplicação automática segura depende do arquivo .network correto. O ArchServer gerará prévia, mas aplicação deve ser validada no ambiente real.")

    warnings.append("Atenção: alterar endereçamento pode causar perda de conectividade (inclusive SSH/admin). Aplique somente com acesso local/console.")

    return ValidationResult(ok=len(errors) == 0, errors=errors, warnings=warnings)


def build_network_plan(data: NetworkPlanInput) -> ActionPlan:
    """Build plan for NetworkManager only. No execution here."""
    if data.manager != "NetworkManager":
        return ActionPlan(
            title="Aplicar configuração de rede",
            description="Gerenciador não suportado para aplicação automática segura. Nenhum comando gerado.",
            commands=[],
            writes=[],
            requires_root=True,
            risk="high",
            backup_paths=[],
            restore_on_failure=False,
        )

    conn = data.connection.strip()
    commands: list[list[str]] = []
    # backup
    commands.append(["nmcli", "-t", "connection", "show", conn])

    if data.ipv4_mode == "dhcp":
        commands.append(["nmcli", "connection", "modify", conn, "ipv4.method", "auto", "ipv4.addresses", "", "ipv4.gateway", "", "ipv4.dns", ""])
    elif data.ipv4_mode == "static":
        dns = " ".join([d for d in [data.ipv4_dns1.strip(), data.ipv4_dns2.strip()] if d])
        commands.append(["nmcli", "connection", "modify", conn, "ipv4.method", "manual", "ipv4.addresses", f"{data.ipv4_address.strip()}/{data.ipv4_prefix.strip()}", "ipv4.gateway", data.ipv4_gateway.strip(), "ipv4.dns", dns])

    if data.ipv6_mode == "auto":
        commands.append(["nmcli", "connection", "modify", conn, "ipv6.method", "auto", "ipv6.addresses", "", "ipv6.gateway", "", "ipv6.dns", ""])
    elif data.ipv6_mode == "static":
        dns6 = " ".join([d for d in [data.ipv6_dns1.strip(), data.ipv6_dns2.strip()] if d])
        commands.append(["nmcli", "connection", "modify", conn, "ipv6.method", "manual", "ipv6.addresses", f"{data.ipv6_address.strip()}/{data.ipv6_prefix.strip()}", "ipv6.gateway", data.ipv6_gateway.strip(), "ipv6.dns", dns6])
    elif data.ipv6_mode == "ignore":
        commands.append(["nmcli", "connection", "modify", conn, "ipv6.method", "ignore"])

    # NOTE: applying connection may drop connectivity. We do not auto restart blindly beyond up.
    commands.append(["nmcli", "connection", "up", conn])
    commands.append(["nmcli", "-f", "IP4,IP6,GENERAL", "device", "show", data.interface.strip()])

    desc = f"Aplicar configuração de rede na interface {data.interface} (NetworkManager, conexão '{conn}')."
    return ActionPlan(
        title="Aplicar configuração de rede (NetworkManager)",
        description=desc,
        commands=commands,
        writes=[],
        requires_root=True,
        backup_paths=[],
        risk="high",
        restore_on_failure=False,
    )


def render_plan_preview(data: NetworkPlanInput) -> str:
    lines = [
        "PRÉVIA DE CONFIGURAÇÃO DE REDE (nenhuma alteração aplicada)",
        f"Interface: {data.interface}",
        f"Gerenciador: {data.manager}",
        f"Conexão: {data.connection or '(não identificada)'}",
        "",
        f"IPv4 modo: {data.ipv4_mode}",
    ]
    if data.ipv4_mode == "static":
        lines += [
            f"IPv4 endereço: {data.ipv4_address}/{data.ipv4_prefix}",
            f"IPv4 gateway: {data.ipv4_gateway}",
            f"IPv4 DNS: {data.ipv4_dns1} {data.ipv4_dns2}".strip(),
        ]
    lines += ["", f"IPv6 modo: {data.ipv6_mode}"]
    if data.ipv6_mode == "static":
        lines += [
            f"IPv6 endereço: {data.ipv6_address}/{data.ipv6_prefix}",
            f"IPv6 gateway: {data.ipv6_gateway}",
            f"IPv6 DNS: {data.ipv6_dns1} {data.ipv6_dns2}".strip(),
        ]
    lines += ["", "AVISO: alterar rede pode derrubar SSH/conexão remota. Não aplique sem acesso local/console."]
    return "\n".join(lines)
