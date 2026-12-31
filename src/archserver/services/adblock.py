from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from archserver.core.models import ActionPlan, Dependency
from archserver.core.settings import config_dir
from archserver.core.system import run, which
from archserver.services.dhcp import DNSMASQ_CONF_PATH, DNSMASQ_SERVICE

DEPENDENCIES = [
    Dependency(
        package="dnsmasq",
        reason="Fornece o servidor DNS usado pelo bloqueio de anúncios (Adblock).",
        required_for="Adblock",
        kind="package",
        command="dnsmasq",
    ),
]

#: Arquivo gerado pelo ArchServer lido pelo dnsmasq (via conf-dir).
ADBLOCK_CONF_PATH = "/etc/dnsmasq.d/archserver-adblock.conf"
#: Config principal do dnsmasq (somente leitura — verificamos se inclui conf-dir).
DNSMASQ_MAIN_CONF = "/etc/dnsmasq.conf"

DEFAULT_SOURCES = [
    {
        "name": "StevenBlack (unified hosts)",
        "url": "https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts",
    },
    {
        "name": "Peter Lowe (ad servers)",
        "url": "https://pgl.yoyo.org/adservers/serverlist.php?hostformat=hosts&showintro=0&mimetype=plaintext",
    },
]

#: Domínios que nunca podem entrar na lista (resolução local / loopback).
PROTECTED_DOMAINS = {
    "localhost",
    "localhost.localdomain",
    "local",
    "broadcasthost",
    "ip6-localhost",
    "ip6-loopback",
    "ip6-localnet",
    "ip6-mcastprefix",
    "ip6-allnodes",
    "ip6-allrouters",
    "ip6-allhosts",
}

_LABEL_R = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
# TLD precisa começar com letra (regra ICANN; também impede IPs puros como "1.2.3.4")
_TLD_R = r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?"
DOMAIN_RE = re.compile(r"^(?:" + _LABEL_R + r"\.)+" + _TLD_R + r"$")

MAX_SOURCE_BYTES = 20 * 1024 * 1024  # 20 MB por fonte
MAX_DOMAINS = 400_000
MAX_SOURCES = 50
MAX_WHITELIST = 5_000


# ---------------------------------------------------------------------------
# Configuração do módulo (fontes + whitelist) — arquivo do usuário, sem root
# ---------------------------------------------------------------------------


@dataclass
class AdblockConfig:
    sources: list[dict[str, str]]
    whitelist: list[str]


def adblock_config_path() -> Path:
    return config_dir() / "adblock.json"


def normalize_domain(raw: str) -> str | None:
    """Normaliza um domínio (minúsculo, sem ponto final). None se inválido."""
    d = (raw or "").strip().lower().rstrip(".")
    if not d or len(d) > 253:
        return None
    if "*" in d or "/" in d or " " in d or "\t" in d:
        return None
    if not DOMAIN_RE.match(d):
        return None
    return d


def normalize_url(url: str) -> str | None:
    """Valida/normaliza uma URL de fonte (apenas http/https). None se inválida."""
    u = (url or "").strip()
    if not u or len(u) > 2048:
        return None
    if any(c in u for c in "\n\r\x00\t "):
        return None
    try:
        parts = urllib.parse.urlparse(u)
    except Exception:
        return None
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return None
    return u


def _sanitize_sources(raw: object) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    if isinstance(raw, list):
        for item in raw:
            if len(out) >= MAX_SOURCES:
                break
            if not isinstance(item, dict):
                continue
            url = normalize_url(str(item.get("url", "")))
            if not url or url in seen:
                continue
            name = str(item.get("name", "")).strip()[:120] or urllib.parse.urlparse(url).netloc
            out.append({"name": name, "url": url})
            seen.add(url)
    return out


def _sanitize_whitelist(raw: object) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    if isinstance(raw, list):
        for item in raw:
            if len(out) >= MAX_WHITELIST:
                break
            d = normalize_domain(str(item))
            if d and d not in seen:
                out.append(d)
                seen.add(d)
    return out


def load_config() -> AdblockConfig:
    """Carrega fontes/whitelist. Ausente/inválido = padrão (nunca falha a UI)."""
    p = adblock_config_path()
    try:
        if not p.exists():
            return AdblockConfig(sources=[dict(s) for s in DEFAULT_SOURCES], whitelist=[])
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("formato inválido")
        sources = _sanitize_sources(data.get("sources"))
        if not sources:
            sources = [dict(s) for s in DEFAULT_SOURCES]
        return AdblockConfig(sources=sources, whitelist=_sanitize_whitelist(data.get("whitelist")))
    except Exception:
        return AdblockConfig(sources=[dict(s) for s in DEFAULT_SOURCES], whitelist=[])


def save_config(config: AdblockConfig) -> Path:
    """Grava a config do módulo de forma atômica (arquivo do usuário, sem root)."""
    p = adblock_config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "sources": _sanitize_sources(config.sources),
        "whitelist": _sanitize_whitelist(config.whitelist),
    }
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)
    return p


# ---------------------------------------------------------------------------
# Cache de listas baixadas (usuário comum — sem privilégio)
# ---------------------------------------------------------------------------


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base) if base else Path.home() / ".cache"
    return root / "archserver" / "adblock"


def _cache_file(url: str) -> Path:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    return cache_dir() / f"{digest}.txt"


def _meta_path() -> Path:
    return cache_dir() / "meta.json"


def load_meta() -> dict:
    try:
        data = json.loads(_meta_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_meta(meta: dict) -> None:
    try:
        d = cache_dir()
        d.mkdir(parents=True, exist_ok=True)
        tmp = _meta_path().with_name(_meta_path().name + ".tmp")
        tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(_meta_path())
    except Exception:
        pass  # meta é auxiliar; o cache em si é a fonte da verdade


# ---------------------------------------------------------------------------
# Parsing de listas de domínios (formatos hosts / domínio puro / AdGuard)
# ---------------------------------------------------------------------------


def _looks_like_ip(token: str) -> bool:
    try:
        ipaddress.ip_address(token)
        return True
    except Exception:
        return False


def parse_domain_list(text: str) -> set[str]:
    """Extrai domínios de listas comuns: hosts (0.0.0.0/127.0.0.1 domínio),
    domínio por linha, `||domínio^` (AdGuard) e comentários `#`."""
    out: set[str] = set()
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip() if "#" in raw else raw.strip()
        if not line:
            continue
        if line.startswith("||") and line.endswith("^"):
            candidates = [line[2:-1]]
        else:
            parts = line.split()
            if len(parts) >= 2 and _looks_like_ip(parts[0]):
                candidates = parts[1:]
            elif len(parts) == 1:
                candidates = parts
            else:
                continue
        for cand in candidates:
            d = normalize_domain(cand)
            if d and d not in PROTECTED_DOMAINS:
                out.add(d)
    return out


def fetch_source(url: str, timeout: float = 20.0) -> str:
    """Baixa uma fonte (http/https apenas) com limite de tamanho."""
    clean = normalize_url(url)
    if not clean:
        raise ValueError(f"URL não permitida (apenas http/https): {url}")
    req = urllib.request.Request(clean, headers={"User-Agent": "ArchServer/1.0 (adblock)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(MAX_SOURCE_BYTES + 1)
    if len(data) > MAX_SOURCE_BYTES:
        raise ValueError("Fonte excede o tamanho máximo de 20 MB.")
    return data.decode("utf-8", errors="replace")


def download_sources(config: AdblockConfig) -> list[dict]:
    """Baixa todas as fontes para o cache do usuário. Nada muda no sistema.

    Retorna por fonte: {name, url, ok, count, error}. Falha em uma fonte
    mantém o cache anterior dela (nunca apaga dado bom por causa de erro).
    """
    results: list[dict] = []
    for src in config.sources:
        url = src["url"]
        item = {"name": src.get("name") or url, "url": url, "ok": False, "count": 0, "error": ""}
        try:
            text = fetch_source(url)
            domains = parse_domain_list(text)
            if not domains:
                raise ValueError("nenhum domínio válido encontrado no conteúdo")
            if len(domains) > MAX_DOMAINS:
                raise ValueError(f"fonte excede o limite de {MAX_DOMAINS:,} domínios".replace(",", "."))
            target = _cache_file(url)
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.parent / (target.name + ".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(target)
            item["ok"] = True
            item["count"] = len(domains)
        except Exception as e:
            item["error"] = str(e)
        results.append(item)

    # Remove caches órfãos de fontes que o usuário removeu.
    try:
        keep = {_cache_file(s["url"]).name for s in config.sources}
        for f in cache_dir().glob("*.txt"):
            if f.name not in keep:
                f.unlink(missing_ok=True)
    except Exception:
        pass

    if any(r["ok"] for r in results):
        meta = load_meta()
        now = datetime.now().isoformat(timespec="seconds")
        meta["updated_at"] = now
        sources_meta = meta.get("sources") if isinstance(meta.get("sources"), dict) else {}
        for r in results:
            if r["ok"]:
                sources_meta[r["url"]] = {"count": r["count"], "fetched_at": now}
        meta["sources"] = sources_meta
        _save_meta(meta)
    return results


def cached_counts(config: AdblockConfig) -> dict[str, int]:
    """Domínios por fonte segundo o meta do cache (leitura barata)."""
    meta = load_meta()
    sources_meta = meta.get("sources") if isinstance(meta.get("sources"), dict) else {}
    counts: dict[str, int] = {}
    for src in config.sources:
        entry = sources_meta.get(src["url"])
        counts[src["url"]] = int(entry.get("count", 0)) if isinstance(entry, dict) else 0
    return counts


def load_cached_domains(config: AdblockConfig) -> tuple[set[str], dict[str, int]]:
    """Une os domínios de todos os caches (fonte da verdade = arquivos)."""
    domains: set[str] = set()
    counts: dict[str, int] = {}
    for src in config.sources:
        cf = _cache_file(src["url"])
        if not cf.exists():
            counts[src["url"]] = 0
            continue
        try:
            parsed = parse_domain_list(cf.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            parsed = set()
        counts[src["url"]] = len(parsed)
        domains |= parsed
    return domains, counts


def last_update() -> str:
    meta = load_meta()
    v = meta.get("updated_at")
    return v if isinstance(v, str) and v else "nunca"


# ---------------------------------------------------------------------------
# Geração dos arquivos (prévia — nada é gravado aqui)
# ---------------------------------------------------------------------------


def apply_whitelist(domains: set[str], whitelist: list[str]) -> set[str]:
    blocked = set(domains)
    for w in whitelist:
        blocked.discard(w)
    blocked -= PROTECTED_DOMAINS
    return blocked


def generate_adblock_conf(domains: set[str]) -> str:
    """Conf do dnsmasq: address=/dominio/0.0.0.0 bloqueia o domínio E subdomínios."""
    header = [
        "# Gerado pelo ArchServer (Adblock) - nao edite manualmente",
        f"# Dominios bloqueados: {len(domains)}",
        "# Reative/desative pelo modulo Adblock da GUI",
    ]
    lines = header + [f"address=/{d}/0.0.0.0" for d in sorted(domains)]
    return "\n".join(lines) + "\n"


def generate_disabled_conf() -> str:
    return (
        "# Gerado pelo ArchServer (Adblock) - DESATIVADO\n"
        "# Nenhuma regra ativa. Reative pelo modulo Adblock da GUI.\n"
    )


# ---------------------------------------------------------------------------
# Status (somente leitura)
# ---------------------------------------------------------------------------


def _conf_stats() -> tuple[int, bool]:
    """Contagem de regras address= e se o conf está ativo (sem addn-hosts/ativo)."""
    count = 0
    active = False
    try:
        with open(ADBLOCK_CONF_PATH, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                s = line.strip()
                if s.startswith("address=/"):
                    count += 1
                    active = True
    except Exception:
        return 0, False
    return count, active


def dnsmasq_conf_dir_status() -> tuple[str, str]:
    """Verifica se /etc/dnsmasq.conf realmente lê /etc/dnsmasq.d.

    Sem isso, o arquivo do ArchServer (DHCP e Adblock) é ignorado pelo dnsmasq.
    """
    try:
        if not os.path.exists(DNSMASQ_MAIN_CONF):
            return (
                "missing",
                "/etc/dnsmasq.conf ausente — o dnsmasq NÃO lê /etc/dnsmasq.d "
                "(adblock e DHCP não terão efeito).",
            )
        with open(DNSMASQ_MAIN_CONF, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                key, value = s.split("=", 1)
                if key.strip() != "conf-dir":
                    continue
                target = value.split(",")[0].strip().rstrip("/")
                if target == "/etc/dnsmasq.d":
                    return "ok", "dnsmasq lê /etc/dnsmasq.d (conf-dir ativo)."
        return (
            "missing",
            "conf-dir=/etc/dnsmasq.d NÃO está ativo em /etc/dnsmasq.conf — adblock e DHCP "
            "não serão lidos. Descomente a linha conf-dir e reinicie o dnsmasq.",
        )
    except Exception as e:
        return "unknown", f"Não foi possível verificar o conf-dir do dnsmasq: {e}"


def _local_ipv4s() -> set[str]:
    ips: set[str] = set()
    if not which("ip"):
        return ips
    r = run(["ip", "-o", "-4", "addr", "show"])
    for line in r.stdout.splitlines():
        parts = line.split()
        if "inet" in parts:
            try:
                ips.add(parts[parts.index("inet") + 1].split("/")[0])
            except Exception:
                pass
    return ips


def dhcp_dns_status() -> tuple[str, str]:
    """Confere se o DHCP do ArchServer distribui este servidor como DNS.

    Se os clientes receberem DNS externo (ex.: 1.1.1.1), o adblock não os afeta.
    """
    if not os.path.exists(DNSMASQ_CONF_PATH):
        return (
            "no_dhcp",
            "DHCP do ArchServer não configurado — o adblock só afeta clientes que "
            "usam este servidor como DNS.",
        )
    values: list[str] = []
    try:
        with open(DNSMASQ_CONF_PATH, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                s = line.strip()
                if s.startswith("#") or "option:dns-server" not in s:
                    continue
                raw = s.split("option:dns-server", 1)[1].lstrip("=,").strip()
                values.extend(v.strip() for v in raw.split(",") if v.strip())
    except Exception as e:
        return "unknown", f"Não foi possível ler a config DHCP: {e}"

    if not values:
        # Sem dhcp-option explícito, o dnsmasq oferece a si mesmo como DNS.
        return "ok", "DHCP do ArchServer ativo — clientes usarão este servidor como DNS."

    local_ips = _local_ipv4s()
    if not local_ips:
        return "unknown", "Não foi possível verificar os IPs locais para comparar com o DNS do DHCP."
    in_local = [v for v in values if v in local_ips]
    if len(in_local) == len(values):
        return "ok", "O DHCP distribui este servidor como DNS — adblock terá efeito."
    if in_local:
        return (
            "partial",
            f"DNS do DHCP misto ({', '.join(values)}) — parte das consultas escapa do adblock. "
            "Use somente o IP deste servidor como DNS no módulo DHCP.",
        )
    return (
        "remote",
        f"O DHCP aponta clientes para DNS externo ({', '.join(values)}) — o adblock NÃO terá "
        "efeito neles. Ajuste o campo DNS do módulo DHCP para o IP deste servidor.",
    )


def get_adblock_status() -> dict:
    """Status somente leitura do módulo."""
    st: dict = {
        "conf": "ausente",
        "domains": 0,
        "service": "desconhecido",
        "conf_dir": "unknown",
        "conf_dir_message": "",
        "dns_clients": "unknown",
        "dns_message": "",
    }
    if os.path.exists(ADBLOCK_CONF_PATH):
        count, active = _conf_stats()
        st["domains"] = count
        st["conf"] = "ativo" if active else "desativado"
    if which("systemctl"):
        r = run(["systemctl", "is-active", DNSMASQ_SERVICE])
        st["service"] = r.stdout.strip() or "desconhecido"
    else:
        st["service"] = "systemctl indisponível"
    st["conf_dir"], st["conf_dir_message"] = dnsmasq_conf_dir_status()
    st["dns_clients"], st["dns_message"] = dhcp_dns_status()
    return st


# ---------------------------------------------------------------------------
# Planos (prévia/aplicação — nada é executado até confirmação + privilégio)
# ---------------------------------------------------------------------------


def build_adblock_plan(domains: set[str]) -> ActionPlan:
    """Plano para ativar o adblock. Nenhum arquivo é gravado aqui."""
    if not domains:
        raise ValueError("Nenhum domínio para bloquear (baixe as listas primeiro).")
    content = generate_adblock_conf(domains)
    return ActionPlan(
        title="Ativar Adblock DNS (dnsmasq)",
        description=(
            f"Bloquear {len(domains)} domínios (e subdomínios) via dnsmasq, "
            "gerando o arquivo de config do ArchServer e reiniciando o serviço."
        ),
        commands=[
            ["dnsmasq", "--test", f"--conf-file={ADBLOCK_CONF_PATH}"],
            ["systemctl", "restart", DNSMASQ_SERVICE],
            ["systemctl", "status", DNSMASQ_SERVICE, "--no-pager", "-l"],
        ],
        writes=[{"path": ADBLOCK_CONF_PATH, "content": content, "mode": "0644"}],
        requires_root=True,
        backup_paths=[ADBLOCK_CONF_PATH],
        risk="medium",
        restore_on_failure=True,
    )


def build_disable_plan() -> ActionPlan:
    """Plano para desativar (mantém o arquivo, só retira as regras)."""
    return ActionPlan(
        title="Desativar Adblock DNS (dnsmasq)",
        description=(
            "Remover as regras de bloqueio do dnsmasq (o arquivo é mantido, "
            "apenas sem regras ativas) e reiniciar o serviço."
        ),
        commands=[
            ["dnsmasq", "--test", f"--conf-file={ADBLOCK_CONF_PATH}"],
            ["systemctl", "restart", DNSMASQ_SERVICE],
            ["systemctl", "status", DNSMASQ_SERVICE, "--no-pager", "-l"],
        ],
        writes=[{"path": ADBLOCK_CONF_PATH, "content": generate_disabled_conf(), "mode": "0644"}],
        requires_root=True,
        backup_paths=[ADBLOCK_CONF_PATH],
        risk="medium",
        restore_on_failure=True,
    )
