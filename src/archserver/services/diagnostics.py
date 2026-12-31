from __future__ import annotations

import json
import platform
import socket
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime

from archserver.core.models import Dependency
from archserver.core.network import get_network_info
from archserver.core.status import collect_dashboard_snapshot
from archserver.core.system import run, which


DEPENDENCIES = [
    Dependency(
        package="systemd",
        reason="Fornece systemctl/journalctl para status e logs de serviços.",
        required_for="Diagnóstico",
        kind="command",
        command="systemctl",
    ),
    Dependency(
        package="systemd",
        reason="Fornece journalctl para leitura de logs.",
        required_for="Diagnóstico",
        kind="command",
        command="journalctl",
    ),
    Dependency(
        package="iproute2",
        reason="Fornece o comando ip para diagnóstico de rede.",
        required_for="Diagnóstico",
        kind="command",
        command="ip",
    ),
]


@dataclass
class CheckResult:
    name: str
    status: str  # ok|attention|fail|not_checked
    message: str
    detail: str = ""


@dataclass
class DiagnosticReport:
    generated_at: str
    host: dict[str, str]
    network: dict[str, object]
    modules: list[dict[str, object]]
    alerts: list[dict[str, str]]
    connectivity: list[dict[str, str]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def service_status(service: str):
    if not which("systemctl"):
        return None
    return run(["systemctl", "status", service, "--no-pager", "-l"])


def service_logs(service: str, lines: int = 80):
    if not which("journalctl"):
        return None
    return run(["journalctl", "-u", service, "-n", str(lines), "--no-pager"])


def _cancelled(flag) -> bool:
    return bool(flag and flag.get("cancelled"))


def check_interface_present() -> CheckResult:
    info = get_network_info()
    up = [i for i in info.interfaces if str(i.state).upper() in {"UP", "UNKNOWN"}]
    if not info.interfaces:
        return CheckResult("Interface de rede", "fail", "Nenhuma interface de rede detectada (além de lo).")
    if not up:
        return CheckResult("Interface de rede", "attention", f"{len(info.interfaces)} interface(s) detectada(s), nenhuma UP.")
    return CheckResult("Interface de rede", "ok", f"{len(up)} interface(s) ativa(s) de {len(info.interfaces)}.", ", ".join(i.name for i in up))


def check_gateway() -> CheckResult:
    info = get_network_info()
    if not info.gateway:
        return CheckResult("Gateway padrão", "attention", "Nenhum gateway padrão detectado (pode ser normal em rede isolada).")
    # ping gateway with short timeout
    if which("ping"):
        res = run(["ping", "-c", "1", "-W", "2", info.gateway])
        if res.ok:
            return CheckResult("Gateway padrão", "ok", f"Gateway {info.gateway} respondeu ao ping.")
        return CheckResult("Gateway padrão", "attention", f"Gateway {info.gateway} não respondeu ao ping (ICMP pode estar bloqueado).")
    # fallback: tcp connect to gateway port 53 not reliable; just report detected
    return CheckResult("Gateway padrão", "ok", f"Gateway detectado: {info.gateway} (ping não disponível para teste).")


def check_dns_resolution(host: str = "archlinux.org", timeout: float = 2.0) -> CheckResult:
    try:
        socket.setdefaulttimeout(timeout)
        start = time.time()
        infos = socket.getaddrinfo(host, None)
        ms = int((time.time() - start) * 1000)
        addrs = sorted({ai[4][0] for ai in infos if ai and ai[4]})
        if addrs:
            return CheckResult("Resolução DNS", "ok", f"{host} resolvido em {ms}ms.", ", ".join(addrs[:3]))
        return CheckResult("Resolução DNS", "attention", f"{host} não retornou endereços.")
    except Exception as e:
        return CheckResult("Resolução DNS", "attention", f"Falha ao resolver {host}: {e} (pode ser normal sem Internet/DNS).")


def check_external_connectivity(host: str = "1.1.1.1", port: int = 443, timeout: float = 2.0) -> CheckResult:
    try:
        start = time.time()
        with socket.create_connection((host, port), timeout=timeout):
            ms = int((time.time() - start) * 1000)
        return CheckResult("Conectividade externa", "ok", f"Conexão TCP {host}:{port} OK ({ms}ms).")
    except Exception as e:
        return CheckResult("Conectividade externa", "attention", f"Sem conectividade externa TCP {host}:{port}: {e} (normal em LAN sem Internet).")


def check_tcp_port(host: str, port: int, timeout: float = 2.0) -> CheckResult:
    try:
        start = time.time()
        with socket.create_connection((host, port), timeout=timeout):
            ms = int((time.time() - start) * 1000)
        return CheckResult(f"Porta TCP {host}:{port}", "ok", f"Porta acessível ({ms}ms).")
    except Exception as e:
        return CheckResult(f"Porta TCP {host}:{port}", "fail", f"Não foi possível conectar: {e}")


def run_connectivity_tests(target_host: str = "", target_port: str = "", cancel_flag=None) -> list[CheckResult]:
    results: list[CheckResult] = []
    for fn in (check_interface_present, check_gateway, check_dns_resolution, check_external_connectivity):
        if _cancelled(cancel_flag):
            results.append(CheckResult("Cancelado", "not_checked", "Testes cancelados pelo usuário."))
            return results
        results.append(fn())

    host = (target_host or "").strip()
    port_s = (target_port or "").strip()
    if host and port_s:
        if _cancelled(cancel_flag):
            results.append(CheckResult("Cancelado", "not_checked", "Testes cancelados pelo usuário."))
            return results
        try:
            port = int(port_s)
            if not (1 <= port <= 65535):
                raise ValueError()
        except Exception:
            results.append(CheckResult("Porta TCP personalizada", "fail", "Porta inválida."))
        else:
            results.append(check_tcp_port(host, port, timeout=2.0))
    return results


def build_diagnostic_report(connectivity: list[CheckResult] | None = None) -> DiagnosticReport:
    snap = collect_dashboard_snapshot()
    net = get_network_info()

    host = {
        "hostname": platform.node() or socket.gethostname(),
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
    }

    modules = []
    for m in snap.modules:
        modules.append({
            "key": m.key,
            "name": m.name,
            "state": m.state,
            "label": m.label,
            "detail": m.detail,
            "configured": m.configured,
            "service": m.service,
            "missing_deps": list(m.missing_deps),
        })

    alerts = [{"level": a.level, "module": a.module, "message": a.message} for a in snap.alerts]
    network = {
        "manager": net.network_manager,
        "gateway": net.gateway,
        "default_route": net.default_route,
        "dns": net.dns_servers,
        "interfaces": [
            {
                "name": i.name,
                "type": i.iface_type,
                "state": i.state,
                "mac": i.mac,
                "ipv4": i.ipv4,
                "ipv6": i.ipv6,
                "manager": i.manager,
                "dhcp_hint": i.dhcp_hint,
            }
            for i in net.interfaces
        ],
        "routes": net.routes[:30],
    }

    notes = [
        "Relatório somente leitura. Não contém senhas/tokens/chaves.",
        "Ausência de Internet não indica falha geral em ambiente LAN.",
    ]

    conn = []
    for c in (connectivity or []):
        conn.append({"name": c.name, "status": c.status, "message": c.message, "detail": c.detail})

    return DiagnosticReport(
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        host=host,
        network=network,
        modules=modules,
        alerts=alerts,
        connectivity=conn,
        errors=list(snap.errors),
        notes=notes,
    )


def report_to_text(report: DiagnosticReport) -> str:
    lines = []
    lines.append("ARCHSERVER - RELATÓRIO DE DIAGNÓSTICO")
    lines.append(f"Gerado em: {report.generated_at}")
    lines.append("")
    lines.append("== Sistema ==")
    for k, v in report.host.items():
        lines.append(f"- {k}: {v}")
    lines.append("")
    lines.append("== Rede ==")
    lines.append(f"- Gerenciador: {report.network.get('manager')}")
    lines.append(f"- Gateway: {report.network.get('gateway') or '(não detectado)'}")
    lines.append(f"- DNS: {', '.join(report.network.get('dns') or []) or '(nenhum)'}")
    for i in report.network.get("interfaces", []):
        lines.append(f"- Interface {i['name']} [{i.get('state')}] tipo={i.get('type')} mac={i.get('mac')} ipv4={i.get('ipv4')} ipv6={i.get('ipv6')} manager={i.get('manager')}")
    lines.append("")
    lines.append("== Módulos ==")
    for m in report.modules:
        lines.append(f"- {m['name']}: {m['label']} ({m['state']}) | {m['detail']} | deps_ausentes={m.get('missing_deps')}")
    lines.append("")
    lines.append("== Alertas ==")
    if not report.alerts:
        lines.append("- Nenhum")
    for a in report.alerts:
        lines.append(f"- [{a['level']}] {a['module']}: {a['message']}")
    lines.append("")
    lines.append("== Conectividade ==")
    if not report.connectivity:
        lines.append("- (não executado)")
    for c in report.connectivity:
        lines.append(f"- [{c['status']}] {c['name']}: {c['message']}")
    lines.append("")
    lines.append("== Erros de consulta ==")
    if not report.errors:
        lines.append("- Nenhum")
    for e in report.errors:
        lines.append(f"- {e}")
    lines.append("")
    lines.append("== Observações ==")
    for n in report.notes:
        lines.append(f"- {n}")
    return "\n".join(lines) + "\n"


def report_to_json(report: DiagnosticReport) -> str:
    return json.dumps(asdict(report), ensure_ascii=False, indent=2)


def sanitize_report_dict(data: dict) -> dict:
    """Remove obvious sensitive keys if present (defense in depth)."""
    sensitive = {"password", "secret", "token", "private_key", "passphrase"}
    def walk(v):
        if isinstance(v, dict):
            out = {}
            for k, val in v.items():
                if str(k).lower() in sensitive:
                    out[k] = "***REDACTED***"
                else:
                    out[k] = walk(val)
            return out
        if isinstance(v, list):
            return [walk(i) for i in v]
        return v
    return walk(data)
