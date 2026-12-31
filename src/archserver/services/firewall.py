from __future__ import annotations

import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field

from archserver.core.models import ActionPlan, Dependency
from archserver.core.system import run, which


DEPENDENCIES = [
    Dependency(
        package="nftables",
        reason="Fornece o firewall nftables (padrão recomendado no Arch).",
        required_for="Firewall",
        kind="package",
        command="nft",
    ),
]

NFT_CONF = "/etc/nftables.conf"
NFT_SERVICE = "nftables.service"
MARK_START = "# BEGIN ARCHSERVER MANAGED RULES"
MARK_END = "# END ARCHSERVER MANAGED RULES"


@dataclass
class FirewallRule:
    name: str = ""
    enabled: bool = True
    chain: str = "input"  # input/output/forward
    action: str = "accept"  # accept/drop/reject
    proto: str = "tcp"  # tcp/udp/icmp/any
    port: str = ""  # 22 or 67-68
    source: str = ""  # ipv4/ipv6/cidr
    destination: str = ""
    iface_in: str = ""
    iface_out: str = ""
    family: str = "any"  # any/ipv4/ipv6
    comment: str = ""


@dataclass
class ValidationResult:
    ok: bool
    errors: list[str]
    warnings: list[str]


def get_firewall_status() -> dict[str, str]:
    status = {
        "installed": "sim" if which("nft") else "não",
        "service": "desconhecido",
        "config": "presente" if os.path.exists(NFT_CONF) else "ausente",
        "conf_path": NFT_CONF,
        "rules": "não verificado",
        "conflicts": "",
    }
    if which("systemctl"):
        r = run(["systemctl", "is-active", NFT_SERVICE])
        status["service"] = r.stdout.strip() or "desconhecido"
    else:
        status["service"] = "systemctl indisponível"
    if which("nft"):
        r = run(["nft", "list", "ruleset"])
        status["rules"] = "carregadas" if r.ok and r.stdout.strip() else ("vazias" if r.ok else "erro ao ler")
    else:
        status["rules"] = "nft indisponível"
    conflicts = detect_conflicts()
    status["conflicts"] = "; ".join(conflicts) if conflicts else "nenhum detectado"
    return status


def detect_conflicts() -> list[str]:
    found = []
    if not which("systemctl"):
        return found
    for svc, label in [
        ("firewalld.service", "firewalld ativo"),
        ("ufw.service", "ufw ativo"),
        ("iptables.service", "iptables.service ativo"),
    ]:
        r = run(["systemctl", "is-active", svc])
        if r.stdout.strip() == "active":
            found.append(label)
    return found


def list_loaded_ruleset() -> str:
    if not which("nft"):
        return "nft não encontrado."
    r = run(["nft", "list", "ruleset"])
    if not r.ok:
        return (r.stderr or r.stdout or "Erro ao listar ruleset").strip()
    return r.stdout.strip() or "(ruleset vazio)"


def list_tables() -> list[str]:
    if not which("nft"):
        return []
    r = run(["nft", "list", "tables"])
    if not r.ok:
        return []
    return [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]


def _valid_port(port: str) -> bool:
    p = port.strip()
    if not p:
        return True
    if p.isdigit():
        n = int(p)
        return 1 <= n <= 65535
    m = re.fullmatch(r"(\d{1,5})\s*-\s*(\d{1,5})", p)
    if not m:
        return False
    a, b = int(m.group(1)), int(m.group(2))
    return 1 <= a <= b <= 65535


def _valid_ip_or_cidr(value: str) -> bool:
    import ipaddress
    v = value.strip()
    if not v:
        return True
    try:
        if "/" in v:
            ipaddress.ip_network(v, strict=False)
        else:
            ipaddress.ip_address(v)
        return True
    except Exception:
        return False


def _is_ipv6(value: str) -> bool:
    import ipaddress
    try:
        if "/" in value:
            return ipaddress.ip_network(value, strict=False).version == 6
        return ipaddress.ip_address(value).version == 6
    except Exception:
        return False


def validate_rule(rule: FirewallRule) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []

    if rule.chain not in {"input", "output", "forward"}:
        errors.append("Chain inválida (use input/output/forward).")
    if rule.action not in {"accept", "drop", "reject"}:
        errors.append("Ação inválida (use accept/drop/reject).")
    if rule.proto not in {"tcp", "udp", "icmp", "any"}:
        errors.append("Protocolo inválido.")
    if rule.port.strip() and rule.proto not in {"tcp", "udp"}:
        errors.append("Porta só pode ser usada com TCP ou UDP.")
    if not _valid_port(rule.port):
        errors.append(f"Porta/intervalo inválido: '{rule.port}'.")
    if not _valid_ip_or_cidr(rule.source):
        errors.append(f"Endereço/CIDR de origem inválido: '{rule.source}'.")
    if not _valid_ip_or_cidr(rule.destination):
        errors.append(f"Endereço/CIDR de destino inválido: '{rule.destination}'.")
    if rule.family not in {"any", "ipv4", "ipv6"}:
        errors.append("Família inválida.")

    # family consistency
    for label, val in [("origem", rule.source), ("destino", rule.destination)]:
        if val.strip():
            v6 = _is_ipv6(val)
            if rule.family == "ipv4" and v6:
                errors.append(f"{label} é IPv6 mas família selecionada é IPv4.")
            if rule.family == "ipv6" and not v6:
                errors.append(f"{label} é IPv4 mas família selecionada é IPv6.")

    if rule.iface_in.strip() and not re.fullmatch(r"[A-Za-z0-9_.:@-]{1,32}", rule.iface_in.strip()):
        errors.append("Interface de entrada inválida.")
    if rule.iface_out.strip() and not re.fullmatch(r"[A-Za-z0-9_.:@-]{1,32}", rule.iface_out.strip()):
        errors.append("Interface de saída inválida.")

    # risky rules warnings
    if rule.chain == "input" and rule.action in {"drop", "reject"} and not rule.port.strip() and not rule.source.strip() and rule.proto == "any":
        warnings.append("Regra DROP/REJECT ampla em INPUT pode bloquear acesso administrativo/SSH. Revise com cuidado.")
    if rule.chain == "input" and rule.action == "drop" and rule.port.strip() == "22" and rule.proto in {"tcp", "any"}:
        warnings.append("Esta regra pode bloquear SSH (porta 22).")
    if rule.action == "accept" and rule.port.strip() == "22":
        warnings.append("Abrir porta 22 permite SSH; confirme que isso é intencional.")

    return ValidationResult(ok=len(errors) == 0, errors=errors, warnings=warnings)


def _nft_quote_comment(comment: str) -> str:
    c = comment.replace('"', "'").strip()
    return c[:120]


def rule_to_nft(rule: FirewallRule) -> str:
    parts: list[str] = []
    if rule.iface_in.strip():
        parts.append(f'iifname "{rule.iface_in.strip()}"')
    if rule.iface_out.strip():
        parts.append(f'oofname "{rule.iface_out.strip()}"')

    # family specific address
    if rule.source.strip():
        src = rule.source.strip()
        if _is_ipv6(src):
            parts.append(f"ip6 saddr {src}")
        else:
            parts.append(f"ip saddr {src}")
    if rule.destination.strip():
        dst = rule.destination.strip()
        if _is_ipv6(dst):
            parts.append(f"ip6 daddr {dst}")
        else:
            parts.append(f"ip daddr {dst}")

    if rule.proto == "icmp":
        # handle icmp/icmpv6; when family any, allow both via meta l4proto? easiest: icmp
        if rule.family == "ipv6" or (rule.family == "any" and (rule.source.strip() and _is_ipv6(rule.source) or rule.destination.strip() and _is_ipv6(rule.destination))):
            parts.append("meta l4proto ipv6-icmp")
        elif rule.family == "ipv4":
            parts.append("ip protocol icmp")
        else:
            # generic: match icmp echo? better split in generation; but here keep simple
            parts.append("meta l4proto { icmp, ipv6-icmp }")
        parts.append(rule.action)
    elif rule.proto in {"tcp", "udp"}:
        parts.append(f"{rule.proto} dport {rule.port.strip().replace(' ', '')}" if rule.port.strip() else f"meta l4proto {rule.proto}")
        parts.append(rule.action)
    else:
        parts.append(rule.action)

    if rule.comment.strip():
        parts.append(f'comment "{_nft_quote_comment(rule.comment)}"')
    return " ".join(parts)


def generate_nft_config(rules: list[FirewallRule], existing_conf: str | None = None) -> str:
    # Only manage our own table. No flush ruleset.
    managed_lines = [
        MARK_START,
        "# Gerado pelo ArchServer — não edite este bloco manualmente",
        "# Tabela própria do ArchServer (não controla regras externas).",
        "table inet archserver {",
        "  chain input {",
        "    type filter hook input priority 0; policy accept;",
    ]
    for r in rules:
        if not r.enabled or r.chain != "input":
            continue
        managed_lines.append(f"    {rule_to_nft(r)}")

    managed_lines += [
        "  }",
        "  chain forward {",
        "    type filter hook forward priority 0; policy accept;",
    ]
    for r in rules:
        if not r.enabled or r.chain != "forward":
            continue
        managed_lines.append(f"    {rule_to_nft(r)}")

    managed_lines += [
        "  }",
        "  chain output {",
        "    type filter hook output priority 0; policy accept;",
    ]
    for r in rules:
        if not r.enabled or r.chain != "output":
            continue
        managed_lines.append(f"    {rule_to_nft(r)}")
    managed_lines += [
        "  }",
        "}",
        MARK_END,
    ]
    managed_block = "\n".join(managed_lines) + "\n"

    if existing_conf is None and os.path.exists(NFT_CONF):
        try:
            existing_conf = open(NFT_CONF, "r", encoding="utf-8", errors="replace").read()
        except Exception:
            existing_conf = None

    if not existing_conf:
        # IMPORTANT: nunca incluir "flush ruleset" automaticamente.
        base = "#!/usr/sbin/nft -f\n"
        return base + "\n" + managed_block

    if MARK_START in existing_conf and MARK_END in existing_conf:
        pre = existing_conf.split(MARK_START)[0]
        post = existing_conf.split(MARK_END)[1]
        return pre.rstrip() + "\n\n" + managed_block + post.lstrip("\n")

    return existing_conf.rstrip() + "\n\n" + managed_block


def parse_managed_rules(conf_text: str | None = None) -> list[FirewallRule]:
    """Best-effort parse of rules inside managed archserver table block."""
    if conf_text is None:
        if not os.path.exists(NFT_CONF):
            return []
        try:
            conf_text = open(NFT_CONF, "r", encoding="utf-8", errors="replace").read()
        except Exception:
            return []
    if MARK_START not in conf_text or MARK_END not in conf_text:
        return []
    block = conf_text.split(MARK_START, 1)[1].split(MARK_END, 1)[0]
    rules: list[FirewallRule] = []
    chain = ""
    for raw in block.splitlines():
        line = raw.strip()
        if line.startswith("chain input"):
            chain = "input"
            continue
        if line.startswith("chain forward"):
            chain = "forward"
            continue
        if line.startswith("chain output"):
            chain = "output"
            continue
        if not chain or not line or line.startswith(("type ", "}", "table ", "#")):
            if line == "}":
                # end of chain or table; ignore
                pass
            continue
        # parse a rule line
        r = FirewallRule(chain=chain)
        # comment
        cm = re.search(r'comment\s+"([^"]*)"', line)
        if cm:
            r.comment = cm.group(1)
            line = re.sub(r'\s+comment\s+"[^"]*"', '', line).strip()
        # action
        m = re.search(r'\b(accept|drop|reject)\b', line)
        if not m:
            continue
        r.action = m.group(1)
        # iface
        mi = re.search(r'iifname\s+"([^"]+)"', line)
        if mi:
            r.iface_in = mi.group(1)
        mo = re.search(r'oofname\s+"([^"]+)"', line)
        if mo:
            r.iface_out = mo.group(1)
        # addr
        ms = re.search(r'\b(?:ip6|ip)\s+saddr\s+([^\s]+)', line)
        if ms:
            r.source = ms.group(1)
        md = re.search(r'\b(?:ip6|ip)\s+daddr\s+([^\s]+)', line)
        if md:
            r.destination = md.group(1)
        # proto/port
        mp = re.search(r'\b(tcp|udp)\s+dport\s+([^\s]+)', line)
        if mp:
            r.proto = mp.group(1)
            r.port = mp.group(2)
        else:
            if "icmp" in line:
                r.proto = "icmp"
            elif "meta l4proto tcp" in line:
                r.proto = "tcp"
            elif "meta l4proto udp" in line:
                r.proto = "udp"
            else:
                r.proto = "any"
        # family guess
        if "ip6" in line or "ipv6-icmp" in line:
            r.family = "ipv6" if "ip " not in line.replace("ip6", "") else "any"
        elif "ip " in line or "icmp" == r.proto:
            r.family = "ipv4" if "ip6" not in line else "any"
        else:
            r.family = "any"
        r.name = r.comment or f"{r.chain}:{r.action}:{r.proto}:{r.port or '*'}"
        rules.append(r)
    return rules


def check_config_conflicts() -> list[str]:
    warnings = []
    if not os.path.exists(NFT_CONF):
        return warnings
    try:
        text = open(NFT_CONF, "r", encoding="utf-8", errors="replace").read()
    except Exception:
        return ["Não foi possível ler /etc/nftables.conf para verificar conflitos."]
    if "flush ruleset" in text and MARK_START not in text:
        warnings.append("/etc/nftables.conf contém 'flush ruleset'. O ArchServer NÃO usará flush ruleset; o bloco gerenciado será anexado/preservado conforme markers.")
    if MARK_START not in text:
        warnings.append("Existe /etc/nftables.conf sem bloco do ArchServer. O bloco gerenciado será ANEXADO (config externa preservada) e será feito backup antes de aplicar.")
    else:
        warnings.append("Existe bloco gerenciado do ArchServer em nftables.conf; ele será substituído (com backup) e o restante do arquivo será preservado.")
    for c in detect_conflicts():
        warnings.append(f"Conflito potencial: {c}. Ajuste manualmente se necessário.")
    return warnings


def validate_plan(rules: list[FirewallRule]) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []
    if not rules:
        warnings.append("Nenhuma regra gerenciada definida. O ArchServer aplicará apenas a tabela 'inet archserver' vazia (policy accept).")
    has_ssh_allow = False
    has_input_drop_broad = False
    for i, r in enumerate(rules, start=1):
        vr = validate_rule(r)
        for e in vr.errors:
            errors.append(f"[regra {i}] {e}")
        for w in vr.warnings:
            warnings.append(f"[regra {i}] {w}")
        if r.enabled and r.chain == "input" and r.action == "accept" and r.proto in {"tcp", "any"} and r.port.strip() in {"22"}:
            has_ssh_allow = True
        if r.enabled and r.chain == "input" and r.action in {"drop", "reject"} and r.proto == "any" and not r.port.strip() and not r.source.strip():
            has_input_drop_broad = True
    if has_input_drop_broad and not has_ssh_allow:
        warnings.append("ATENÇÃO: há regra ampla de DROP/REJECT em INPUT sem regra explícita de SSH (22/tcp). Isso pode causar perda de acesso remoto.")
    for w in check_config_conflicts():
        warnings.append(w)
    return ValidationResult(ok=len(errors) == 0, errors=errors, warnings=warnings)


def build_firewall_plan(rules: list[FirewallRule]) -> ActionPlan:
    content = generate_nft_config(rules)
    return ActionPlan(
        title="Aplicar firewall (nftables) - bloco ArchServer",
        description=(
            "Aplica apenas o bloco gerenciado do ArchServer (tabela inet archserver). "
            "Faz backup, valida com nft -c e recarrega nftables.service somente após confirmação."
        ),
        commands=[
            ["nft", "-c", "-f", NFT_CONF],
            ["systemctl", "enable", "--now", NFT_SERVICE],
            ["systemctl", "restart", NFT_SERVICE],
            ["systemctl", "status", NFT_SERVICE, "--no-pager", "-l"],
        ],
        writes=[{"path": NFT_CONF, "content": content, "mode": "0644"}],
        requires_root=True,
        backup_paths=[NFT_CONF],
        risk="high",
        restore_on_failure=True,
    )


def build_apply_preview(rules: list[FirewallRule]) -> str:
    return generate_nft_config(rules)


def profile_basic() -> list[FirewallRule]:
    # Conservador MAS seguro: não define policy drop e não bloqueia SSH.
    # O usuário pode adicionar regra de drop depois (com aviso).
    return [
        FirewallRule(name="Permitir loopback", chain="input", action="accept", proto="any", iface_in="lo", comment="archserver: loopback"),
        FirewallRule(name="Permitir SSH (ajuste conforme necessário)", chain="input", action="accept", proto="tcp", port="22", comment="archserver: ssh"),
        FirewallRule(name="Permitir ICMP (ping)", chain="input", action="accept", proto="icmp", comment="archserver: icmp"),
    ]


def profile_dhcp() -> list[FirewallRule]:
    return [
        FirewallRule(name="Permitir DHCP servidor (UDP 67)", chain="input", action="accept", proto="udp", port="67", comment="archserver: dhcp server"),
        FirewallRule(name="Permitir DHCP cliente/resposta (UDP 68)", chain="input", action="accept", proto="udp", port="68", comment="archserver: dhcp client"),
    ]


def profile_samba() -> list[FirewallRule]:
    return [
        FirewallRule(name="Samba NetBIOS Name", chain="input", action="accept", proto="udp", port="137", comment="archserver: samba"),
        FirewallRule(name="Samba NetBIOS Datagram", chain="input", action="accept", proto="udp", port="138", comment="archserver: samba"),
        FirewallRule(name="Samba NetBIOS Session", chain="input", action="accept", proto="tcp", port="139", comment="archserver: samba"),
        FirewallRule(name="Samba SMB", chain="input", action="accept", proto="tcp", port="445", comment="archserver: samba"),
    ]
