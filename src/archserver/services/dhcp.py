from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass

from archserver.core.models import ActionPlan, Dependency
from archserver.core.system import run, which


DEPENDENCIES = [
    Dependency(
        package="dnsmasq",
        reason="Fornece servidor DHCP/DNS leve (backend usado pelo módulo DHCP).",
        required_for="DHCP",
        kind="package",
        command="dnsmasq",
    ),
    Dependency(
        package="iproute2",
        reason="Usado para listar interfaces e rotas (comando ip).",
        required_for="DHCP/Rede",
        kind="package",
        command="ip",
    ),
]

DNSMASQ_CONF_PATH = "/etc/dnsmasq.d/archserver-dhcp.conf"
DNSMASQ_SERVICE = "dnsmasq.service"


@dataclass
class DhcpConfig:
    interface: str = ""
    range_start: str = "192.168.1.100"
    range_end: str = "192.168.1.200"
    netmask: str = "255.255.255.0"
    gateway: str = "192.168.1.1"
    dns: str = "1.1.1.1"
    lease_time: str = "12h"
    domain: str = ""  # optional
    backend: str = "dnsmasq"


@dataclass
class ValidationResult:
    ok: bool
    errors: list[str]
    warnings: list[str]


def _is_valid_ipv4(value: str) -> bool:
    try:
        ip = ipaddress.IPv4Address(value.strip())
        return bool(ip)
    except Exception:
        return False


def _normalize_lease(value: str) -> str:
    v = value.strip().lower()
    return v


def _lease_valid(value: str) -> bool:
    v = _normalize_lease(value)
    if not v:
        return False
    if v.isdigit():
        return int(v) > 0
    # allow formats like 12h, 30m, 7d, infinite
    if v == "infinite":
        return True
    num = v[:-1]
    unit = v[-1]
    return num.isdigit() and int(num) > 0 and unit in {"m", "h", "d"}


def get_interface_ipv4(interface: str) -> list[str]:
    """Read-only: return IPv4 addresses (no prefix) for interface."""
    if not interface or not which("ip"):
        return []
    res = run(["ip", "-o", "-4", "addr", "show", "dev", interface])
    ips = []
    if not res.ok:
        return ips
    for line in res.stdout.splitlines():
        parts = line.split()
        if "inet" in parts:
            try:
                ip = parts[parts.index("inet") + 1].split("/")[0]
                ips.append(ip)
            except Exception:
                pass
    return ips


def interface_exists(interface: str) -> bool:
    return bool(interface) and os.path.isdir(f"/sys/class/net/{interface}")


def interface_is_up(interface: str) -> bool:
    try:
        with open(f"/sys/class/net/{interface}/operstate", "r", encoding="utf-8") as f:
            return f.read().strip() in {"up", "unknown"}  # unknown is common for some tunnels
    except Exception:
        return False


def detect_dhcp_conflicts() -> list[str]:
    """Read-only best-effort conflict detection."""
    conflicts = []
    for svc, label in [
        ("dnsmasq.service", "dnsmasq já está ativo"),
        ("kea-dhcp4.service", "kea-dhcp4 já está ativo"),
        ("dhcpd4.service", "dhcpd4 (ISC DHCP) já está ativo"),
        ("udhcpd.service", "udhcpd já está ativo"),
    ]:
        if which("systemctl"):
            r = run(["systemctl", "is-active", svc])
            if r.stdout.strip() == "active":
                conflicts.append(label)
    # port 67/udp best-effort
    if which("ss"):
        r = run(["ss", "-lunp", "sport", "=", ":67"])
        lines = [ln for ln in r.stdout.splitlines() if ln.strip() and not ln.lower().startswith("state")]
        if lines:
            conflicts.append("Porta 67/UDP já está em uso (possível outro servidor DHCP)")
    return conflicts


def validate_config(config: DhcpConfig) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []

    iface = config.interface.strip()
    if not iface:
        errors.append("Selecione uma interface de rede.")
    elif not interface_exists(iface):
        errors.append(f"Interface '{iface}' não existe.")
    else:
        if not interface_is_up(iface):
            errors.append(f"Interface '{iface}' não está ativa (operstate down).")
        ips = get_interface_ipv4(iface)
        if not ips:
            warnings.append(f"Interface '{iface}' não possui IPv4 configurado. O DHCP pode não funcionar como esperado (o ArchServer não configura IP estático automaticamente).")

    for label, value in [("IP inicial", config.range_start), ("IP final", config.range_end), ("Máscara de rede", config.netmask), ("Gateway", config.gateway)]:
        if not _is_valid_ipv4(value):
            errors.append(f"{label} inválido: '{value}'.")

    # DNS can be one or more comma/space separated
    dns_items = [d.strip() for d in config.dns.replace(",", " ").split() if d.strip()]
    if not dns_items:
        errors.append("Informe ao menos um DNS.")
    else:
        for d in dns_items:
            if not _is_valid_ipv4(d):
                errors.append(f"DNS inválido: '{d}'.")

    if not _lease_valid(config.lease_time):
        errors.append("Tempo de concessão inválido (use ex.: 30m, 12h, 1d ou infinite).")

    # Network/range checks
    if _is_valid_ipv4(config.range_start) and _is_valid_ipv4(config.range_end) and _is_valid_ipv4(config.netmask):
        try:
            net = ipaddress.IPv4Network(f"{config.range_start}/{config.netmask}", strict=False)
            start = ipaddress.IPv4Address(config.range_start.strip())
            end = ipaddress.IPv4Address(config.range_end.strip())
            if start not in net:
                errors.append("IP inicial não pertence à sub-rede da máscara informada.")
            if end not in net:
                errors.append("IP final não pertence à sub-rede da máscara informada.")
            if int(end) < int(start):
                errors.append("IP final deve ser maior ou igual ao IP inicial.")
            if _is_valid_ipv4(config.gateway):
                gw = ipaddress.IPv4Address(config.gateway.strip())
                if gw not in net:
                    errors.append("Gateway não pertence à sub-rede informada.")
                if start <= gw <= end:
                    errors.append("Gateway conflita com a faixa DHCP.")
            # server IP conflict
            if iface and interface_exists(iface):
                for ipstr in get_interface_ipv4(iface):
                    ip = ipaddress.IPv4Address(ipstr)
                    if ip not in net:
                        warnings.append(f"IP do servidor na interface ({ipstr}) não está na mesma sub-rede da faixa.")
                    if start <= ip <= end:
                        errors.append(f"IP do servidor ({ipstr}) conflita com a faixa DHCP.")
            # broadcast/network sanity
            if start == net.network_address or end == net.broadcast_address:
                errors.append("A faixa não pode incluir o endereço de rede ou broadcast.")
        except Exception as e:
            errors.append(f"Falha ao validar sub-rede: {e}")

    # domain optional: basic check
    if config.domain.strip():
        dom = config.domain.strip()
        if " " in dom or "." not in dom:
            warnings.append("Domínio local parece incomum; verifique (ex.: lan.local).")

    # conflicts (warnings, but important)
    for c in detect_dhcp_conflicts():
        warnings.append(f"Conflito potencial: {c}. Verifique antes de aplicar.")

    # existing config warning
    if os.path.exists(DNSMASQ_CONF_PATH):
        warnings.append(f"Já existe {DNSMASQ_CONF_PATH} (será feito backup antes de sobrescrever, se você confirmar).")
    elif os.path.exists("/etc/dnsmasq.conf"):
        warnings.append("/etc/dnsmasq.conf já existe; o ArchServer usará /etc/dnsmasq.d/archserver-dhcp.conf para evitar conflito (será feito backup se esse arquivo existir).")

    return ValidationResult(ok=(len(errors) == 0), errors=errors, warnings=warnings)



def get_dhcp_status() -> dict[str, str]:
    """Read-only service/config status."""
    status = {"service": "desconhecido", "config": "ausente", "conf_path": DNSMASQ_CONF_PATH}
    if os.path.exists(DNSMASQ_CONF_PATH):
        status["config"] = "presente"
    if which("systemctl"):
        r = run(["systemctl", "is-active", DNSMASQ_SERVICE])
        status["service"] = r.stdout.strip() or "desconhecido"
    else:
        status["service"] = "systemctl indisponível"
    return status

def generate_dnsmasq_config(config: DhcpConfig) -> str:
    iface = config.interface.strip()
    start = config.range_start.strip()
    end = config.range_end.strip()
    mask = config.netmask.strip()
    gw = config.gateway.strip()
    dns = ",".join([d.strip() for d in config.dns.replace(",", " ").split() if d.strip()])
    lease = _normalize_lease(config.lease_time)
    domain = config.domain.strip()

    lines = [
        "# Gerado pelo ArchServer (DHCP) — revise antes de aplicar",
        f"interface={iface}",
        "bind-interfaces",
        f"dhcp-range={start},{end},{mask},{lease}",
        f"dhcp-option=option:router,{gw}",
        f"dhcp-option=option:dns-server,{dns}",
        "dhcp-authoritative",
        "log-dhcp",
    ]
    if domain:
        lines.insert(4, f"domain={domain}")
        lines.append(f"local=/{domain}/")
    return "\n".join(lines) + "\n"


def build_dhcp_plan(config: DhcpConfig) -> ActionPlan:
    """Build a real preview/apply plan. No files are written/applied here."""
    content = generate_dnsmasq_config(config)
    return ActionPlan(
        title="Configurar DHCP (dnsmasq)",
        description=(
            "Aplicar configuração DHCP via dnsmasq. "
            f"Interface: {config.interface or '(não definida)'}; faixa: {config.range_start}-{config.range_end}; "
            f"gateway: {config.gateway}; dns: {config.dns}; lease: {config.lease_time}."
        ),
        commands=[
            ["dnsmasq", "--test", f"--conf-file={DNSMASQ_CONF_PATH}"],
            ["systemctl", "enable", "--now", DNSMASQ_SERVICE],
            ["systemctl", "restart", DNSMASQ_SERVICE],
            ["systemctl", "status", DNSMASQ_SERVICE, "--no-pager", "-l"],
        ],
        writes=[{"path": DNSMASQ_CONF_PATH, "content": content, "mode": "0644"}],
        requires_root=True,
        backup_paths=[DNSMASQ_CONF_PATH],
        risk="medium",
        restore_on_failure=True,
    )
