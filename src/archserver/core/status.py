from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from archserver.core.dependencies import check_dependencies, missing_packages
from archserver.core.network import get_network_info
from archserver.core.privileges import get_privilege_status
from archserver.services import adblock, dhcp, firewall, network, samba
from archserver.services.dhcp import DNSMASQ_CONF_PATH, DNSMASQ_SERVICE, get_dhcp_status
from archserver.services.firewall import NFT_CONF, NFT_SERVICE, detect_conflicts, get_firewall_status, parse_managed_rules
from archserver.services.samba import SMB_CONF, SMB_SERVICE, get_samba_status, parse_managed_shares


@dataclass
class ModuleStatus:
    key: str
    name: str
    state: str  # operational|stopped|missing|attention|error|not_configured
    label: str
    detail: str = ""
    missing_deps: list[str] = field(default_factory=list)
    configured: bool = False
    service: str = ""


@dataclass
class Alert:
    level: str  # warning|error|info
    module: str
    module_key: str
    message: str


@dataclass
class DashboardSnapshot:
    generated_at: str
    privilege: str
    network_manager: str
    interfaces: list[dict[str, str]]
    gateway: str
    modules: list[ModuleStatus]
    alerts: list[Alert]
    errors: list[str] = field(default_factory=list)


def _service_state(raw: str) -> tuple[str, str]:
    v = (raw or "").strip().lower()
    if v == "active":
        return "operational", "Operacional"
    if v in {"inactive", "dead"}:
        return "stopped", "Parado"
    if v in {"failed"}:
        return "error", "Erro"
    if v in {"activating", "deactivating", "reloading"}:
        return "attention", "Atenção"
    if v in {"unknown", "desconhecido", "not-found", "could not be found", ""}:
        return "attention", "Desconhecido"
    # systemctl sometimes returns "inactive" etc; fallback
    return "attention", v


def _module_dhcp() -> tuple[ModuleStatus, list[Alert]]:
    alerts: list[Alert] = []
    deps = check_dependencies(dhcp.DEPENDENCIES)
    missing = missing_packages(deps)
    st = get_dhcp_status()
    service_raw = st.get("service", "desconhecido")
    configured = st.get("config") == "presente" or DNSMASQ_CONF_PATH and False
    # configured based on actual file
    import os
    configured = os.path.exists(DNSMASQ_CONF_PATH)
    state, label = _service_state(service_raw)

    if missing:
        state, label = "missing", "Dependência ausente"
        alerts.append(Alert("warning", "DHCP", "dhcp", f"Dependência ausente: {', '.join(missing)}."))
    elif not configured:
        state, label = "not_configured", "Não configurado"
    elif state == "stopped":
        alerts.append(Alert("warning", "DHCP", "dhcp", "DHCP configurado, mas serviço parado."))
    elif state == "error":
        alerts.append(Alert("error", "DHCP", "dhcp", f"Serviço DHCP em erro ({service_raw})."))

    detail = f"Serviço: {service_raw} | Config: {'presente' if configured else 'ausente'}"
    return ModuleStatus("dhcp", "DHCP", state, label, detail, missing, configured, service_raw), alerts


def _module_samba() -> tuple[ModuleStatus, list[Alert]]:
    alerts: list[Alert] = []
    deps = check_dependencies(samba.DEPENDENCIES)
    missing = missing_packages(deps)
    st = get_samba_status()
    service_raw = st.get("service", "desconhecido")
    # configured if managed block exists or smb.conf has archserver block
    try:
        shares = parse_managed_shares()
        configured = len(shares) > 0
    except Exception:
        configured = st.get("config") == "presente"
    state, label = _service_state(service_raw)

    if missing:
        state, label = "missing", "Dependência ausente"
        alerts.append(Alert("warning", "Samba", "samba", f"Dependência ausente: {', '.join(missing)}."))
    elif not configured:
        # smb may be installed/running but not configured by ArchServer
        if state == "operational":
            state, label = "attention", "Sem config do ArchServer"
            alerts.append(Alert("info", "Samba", "samba", "Samba ativo, mas sem compartilhamentos gerenciados pelo ArchServer."))
        else:
            state, label = "not_configured", "Não configurado"
    elif state == "stopped":
        alerts.append(Alert("warning", "Samba", "samba", "Samba configurado, mas serviço parado."))
    elif state == "error":
        alerts.append(Alert("error", "Samba", "samba", f"Serviço Samba em erro ({service_raw})."))

    detail = f"Serviço: {service_raw} | Config gerenciada: {'sim' if configured else 'não'}"
    return ModuleStatus("samba", "Samba", state, label, detail, missing, configured, service_raw), alerts


def _module_firewall() -> tuple[ModuleStatus, list[Alert]]:
    alerts: list[Alert] = []
    deps = check_dependencies(firewall.DEPENDENCIES)
    missing = missing_packages(deps)
    st = get_firewall_status()
    service_raw = st.get("service", "desconhecido")
    try:
        rules = parse_managed_rules()
        configured = len(rules) > 0 or st.get("config") == "presente"
        has_managed = len(rules) > 0
    except Exception:
        configured = st.get("config") == "presente"
        has_managed = False
    state, label = _service_state(service_raw)

    if missing:
        state, label = "missing", "Dependência ausente"
        alerts.append(Alert("warning", "Firewall", "firewall", f"Dependência ausente: {', '.join(missing)}."))
    elif not configured:
        state, label = "not_configured", "Não configurado"
    elif state == "stopped":
        if has_managed:
            alerts.append(Alert("warning", "Firewall", "firewall", "Firewall com regras gerenciadas, mas serviço parado."))
        else:
            alerts.append(Alert("info", "Firewall", "firewall", "Serviço nftables parado (sem regras gerenciadas pelo ArchServer)."))
    elif state == "error":
        alerts.append(Alert("error", "Firewall", "firewall", f"Serviço nftables em erro ({service_raw})."))

    for c in detect_conflicts():
        alerts.append(Alert("warning", "Firewall", "firewall", f"Conflito potencial: {c}."))

    detail = f"Serviço: {service_raw} | Config: {st.get('config', '?')} | Regras gerenciadas: {'sim' if has_managed else 'não'}"
    return ModuleStatus("firewall", "Firewall (nftables)", state, label, detail, missing, configured, service_raw), alerts


def _module_adblock() -> tuple[ModuleStatus, list[Alert]]:
    alerts: list[Alert] = []
    deps = check_dependencies(adblock.DEPENDENCIES)
    missing = missing_packages(deps)
    st = adblock.get_adblock_status()
    service_raw = st.get("service", "desconhecido")
    conf_state = st.get("conf", "ausente")  # ativo | desativado | ausente
    domains = int(st.get("domains", 0) or 0)
    configured = conf_state == "ativo" and domains > 0
    state, label = _service_state(service_raw)

    if missing:
        state, label = "missing", "Dependência ausente"
        alerts.append(Alert("warning", "Adblock", "adblock", f"Dependência ausente: {', '.join(missing)}."))
    elif conf_state == "ausente":
        state, label = "not_configured", "Não configurado"
    elif conf_state == "desativado":
        state, label = "stopped", "Desativado"
    elif state == "stopped":
        alerts.append(Alert("warning", "Adblock", "adblock", "Adblock configurado, mas dnsmasq parado."))
    elif state == "error":
        alerts.append(Alert("error", "Adblock", "adblock", f"Serviço dnsmasq em erro ({service_raw})."))

    if st.get("conf_dir") != "ok":
        alerts.append(Alert("warning", "Adblock", "adblock", st.get("conf_dir_message", "")))
    if st.get("dns_clients") in {"remote", "partial"}:
        alerts.append(Alert("warning", "Adblock", "adblock", st.get("dns_message", "")))

    detail = f"Serviço: {service_raw} | Domínios: {domains} | Conf: {conf_state}"
    return ModuleStatus("adblock", "Adblock (DNS)", state, label, detail, missing, configured, service_raw), alerts


def collect_dashboard_snapshot() -> DashboardSnapshot:
    errors: list[str] = []
    modules: list[ModuleStatus] = []
    alerts: list[Alert] = []

    # privilege
    try:
        priv = get_privilege_status().detail
    except Exception as e:
        priv = "indisponível"
        errors.append(f"Privilégio: {e}")

    # network
    interfaces: list[dict[str, str]] = []
    network_manager = "não identificado"
    gateway = ""
    try:
        net = get_network_info()
        network_manager = net.network_manager
        gateway = net.gateway or ""
        for iface in net.interfaces:
            addrs = ", ".join(iface.addresses) if iface.addresses else "sem IP"
            interfaces.append({"name": iface.name, "state": iface.state or "?", "addresses": addrs})
        if not net.interfaces:
            alerts.append(Alert("warning", "Rede", "network", "Nenhuma interface de rede detectada (além de lo)."))
        for n in net.notes:
            alerts.append(Alert("info", "Rede", "network", n))
    except Exception as e:
        errors.append(f"Rede: {e}")
        alerts.append(Alert("error", "Rede", "network", f"Falha ao consultar rede: {e}"))

    # modules
    for fn in (_module_dhcp, _module_adblock, _module_samba, _module_firewall):
        try:
            mod, malerts = fn()
            modules.append(mod)
            alerts.extend(malerts)
        except Exception as e:
            errors.append(f"Módulo: {e}")

    return DashboardSnapshot(
        generated_at=datetime.now().strftime("%H:%M:%S"),
        privilege=priv,
        network_manager=network_manager,
        interfaces=interfaces,
        gateway=gateway,
        modules=modules,
        alerts=alerts,
        errors=errors,
    )
