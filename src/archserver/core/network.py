from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field

from archserver.core.system import run, which


@dataclass
class NetworkInterface:
    name: str
    state: str = ""
    mac: str = ""
    addresses: list[str] = field(default_factory=list)  # compat: "ip/prefix"
    ipv4: list[str] = field(default_factory=list)
    ipv6: list[str] = field(default_factory=list)
    iface_type: str = ""
    mtu: str = ""
    manager: str = "desconhecido"
    connection: str = ""
    dhcp_hint: str = "desconhecido"  # dhcp/static/unknown


@dataclass
class NetworkInfo:
    interfaces: list[NetworkInterface] = field(default_factory=list)
    default_route: str = ""
    gateway: str = ""
    network_manager: str = "não identificado"
    dns_servers: list[str] = field(default_factory=list)
    routes: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def detect_network_manager() -> str:
    # Read-only detection
    if which("systemctl"):
        for svc, label in [
            ("NetworkManager.service", "NetworkManager"),
            ("systemd-networkd.service", "systemd-networkd"),
            ("dhcpcd.service", "dhcpcd"),
            ("iwd.service", "iwd"),
        ]:
            res = run(["systemctl", "is-active", svc])
            if res.stdout.strip() == "active":
                return label
    if which("nmcli"):
        return "NetworkManager (nmcli presente)"
    if which("networkctl"):
        return "systemd-networkd (networkctl presente)"
    return "não identificado"


def _read_dns() -> list[str]:
    servers: list[str] = []
    # resolv.conf (read-only)
    for path in ("/etc/resolv.conf",):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("nameserver "):
                        val = line.split(None, 1)[1].strip()
                        if val and val not in servers:
                            servers.append(val)
        except Exception:
            pass
    return servers


def _nm_device_map() -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    if not which("nmcli"):
        return out
    r = run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"])
    if not r.ok:
        return out
    for line in r.stdout.splitlines():
        # DEVICE:TYPE:STATE:CONNECTION
        parts = line.split(":", 3)
        if len(parts) < 4:
            continue
        dev, typ, state, conn = parts
        if not dev or dev == "lo":
            continue
        out[dev] = {"type": typ, "state": state, "connection": conn}
    return out


def _nm_managed(dev: str) -> str | None:
    if not which("nmcli"):
        return None
    r = run(["nmcli", "-t", "-f", "GENERAL.MANAGED,IP4.GATEWAY,IP4.DNS", "device", "show", dev])
    if not r.ok:
        return None
    for line in r.stdout.splitlines():
        if line.startswith("GENERAL.MANAGED:"):
            return line.split(":", 1)[1].strip()
    return None


def _networkctl_status(dev: str) -> str:
    if not which("networkctl"):
        return ""
    r = run(["networkctl", "status", dev, "--no-pager", "-l"])
    return r.stdout if r.ok else ""


def _detect_manager_for_interface(name: str, global_manager: str, nm_map: dict[str, dict[str, str]]) -> tuple[str, str, str]:
    """Returns (manager, connection, dhcp_hint)."""
    connection = ""
    dhcp_hint = "desconhecido"

    if name in nm_map:
        info = nm_map[name]
        connection = info.get("connection", "")
        managed = _nm_managed(name)
        if managed == "yes" or global_manager == "NetworkManager":
            # heuristic for dhcp
            if which("nmcli") and connection and connection not in {"--", ""}:
                r = run(["nmcli", "-t", "-f", "IP4.METHOD,IP6.METHOD", "connection", "show", connection])
                if r.ok:
                    txt = r.stdout.lower()
                    if "method:auto" in txt or "method:dhcp" in txt:
                        dhcp_hint = "dhcp"
                    elif "method:manual" in txt:
                        dhcp_hint = "static"
            return "NetworkManager", connection, dhcp_hint
        if managed == "no":
            return "não gerenciado (NetworkManager)", connection, dhcp_hint

    # systemd-networkd
    if which("networkctl"):
        r = run(["networkctl", "list", name, "--no-pager"])
        if r.ok and name in r.stdout:
            st = _networkctl_status(name)
            low = st.lower()
            if "dhcp4" in low or "dhcpv4" in low:
                dhcp_hint = "dhcp"
            elif "static" in low:
                dhcp_hint = "static"
            if global_manager == "systemd-networkd" or "networkd" in low:
                return "systemd-networkd", "", dhcp_hint

    if global_manager in {"dhcpcd", "iwd"}:
        return global_manager, "", dhcp_hint

    return "desconhecido/manual", connection, dhcp_hint


def _iface_type(name: str) -> str:
    if name.startswith("wl"):
        return "wifi"
    if name.startswith("en") or name.startswith("eth"):
        return "ethernet"
    if name.startswith("lo"):
        return "loopback"
    if name.startswith("br"):
        return "bridge"
    if name.startswith("vlan") or "." in name:
        return "vlan"
    if name.startswith("wg"):
        return "wireguard"
    if name.startswith("tun") or name.startswith("tap"):
        return "tun/tap"
    if name.startswith("docker") or name.startswith("veth"):
        return "virtual"
    p = f"/sys/class/net/{name}/type"
    try:
        t = open(p).read().strip()
        return {"1": "ethernet", "772": "loopback"}.get(t, t)
    except Exception:
        return ""


def get_network_info() -> NetworkInfo:
    info = NetworkInfo(network_manager=detect_network_manager())
    info.dns_servers = _read_dns()
    if not which("ip"):
        info.notes.append("Comando 'ip' não encontrado (pacote iproute2).")
        return info

    nm_map = _nm_device_map()

    addr = run(["ip", "-o", "addr", "show"])
    by_name: dict[str, NetworkInterface] = {}
    if addr.ok:
        for line in addr.stdout.splitlines():
            parts = line.split()
            if len(parts) < 4:
                continue
            name = parts[1]
            fam = parts[2]
            ip = parts[3]
            if name == "lo":
                continue
            iface = by_name.setdefault(name, NetworkInterface(name=name))
            if fam in ("inet", "inet6"):
                iface.addresses.append(ip)
                if fam == "inet":
                    iface.ipv4.append(ip)
                else:
                    iface.ipv6.append(ip)

    link = run(["ip", "-o", "link", "show"])
    if link.ok:
        for line in link.stdout.splitlines():
            parts = line.split()
            if len(parts) < 2:
                continue
            name = parts[1].rstrip(":")
            if name == "lo":
                continue
            iface = by_name.setdefault(name, NetworkInterface(name=name))
            if "state" in parts:
                try:
                    iface.state = parts[parts.index("state") + 1]
                except Exception:
                    pass
            if "mtu" in parts:
                try:
                    iface.mtu = parts[parts.index("mtu") + 1]
                except Exception:
                    pass
            if "link/ether" in parts:
                try:
                    iface.mac = parts[parts.index("link/ether") + 1]
                except Exception:
                    pass

    # routes
    route = run(["ip", "route", "show"])
    if route.ok:
        info.routes = [ln.strip() for ln in route.stdout.splitlines() if ln.strip()]
    route6 = run(["ip", "-6", "route", "show"])
    if route6.ok:
        info.routes.extend([ln.strip() for ln in route6.stdout.splitlines() if ln.strip()])

    def_route = run(["ip", "route", "show", "default"])
    if def_route.ok and def_route.stdout.strip():
        line = def_route.stdout.strip().splitlines()[0]
        info.default_route = line
        parts = line.split()
        if "via" in parts:
            try:
                info.gateway = parts[parts.index("via") + 1]
            except Exception:
                pass
    else:
        info.notes.append("Sem rota padrão detectada.")

    # enrich
    for name, iface in by_name.items():
        iface.iface_type = _iface_type(name)
        iface.manager, iface.connection, iface.dhcp_hint = _detect_manager_for_interface(name, info.network_manager, nm_map)
        # NM may provide better type/state
        if name in nm_map:
            iface.iface_type = iface.iface_type or nm_map[name].get("type", "")
            if nm_map[name].get("state"):
                iface.state = iface.state or nm_map[name]["state"]

    info.interfaces = [by_name[k] for k in sorted(by_name.keys())]
    if not info.dns_servers:
        info.notes.append("Nenhum DNS encontrado em /etc/resolv.conf.")
    return info
