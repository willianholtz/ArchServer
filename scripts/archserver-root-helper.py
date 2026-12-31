#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime

ALLOWED_WRITE_PATHS = {
    "/etc/dnsmasq.d/archserver-dhcp.conf",
    "/etc/dnsmasq.d/archserver-adblock.conf",
    "/etc/samba/smb.conf",
    "/etc/nftables.conf",
}
ALLOWED_BACKUP_PATHS = set(ALLOWED_WRITE_PATHS)
ALLOWED_MODES = {"0644", "0600"}

# Per-path content size limits (chars). Adblock conf holds one address= line
# per blocked domain, so it legitimately needs a much larger budget than the
# regular config files.
DEFAULT_WRITE_LIMIT = 256 * 1024
WRITE_SIZE_LIMITS = {
    "/etc/dnsmasq.d/archserver-adblock.conf": 32 * 1024 * 1024,
}
# Adblock conf may only contain comments, blank lines and address=/domain/0.0.0.0
# Labels: alfanuméricos com hífen; TLD must start with a letter (ICANN) — this
# also rejects pure IPv4 addresses such as 1.2.3.4 from sneaking in as "domains".
_DOMAIN_PATTERN = (
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*"
    r"\.[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?"
)
ADDRESS_LINE_RE = re.compile(r"^address=/" + _DOMAIN_PATTERN + r"/0\.0\.0\.0$")
ADBLOCK_MAX_LINES = 600_000
ALLOWED_SYSTEMCTL_ACTIONS = {
    "start", "stop", "restart", "enable", "disable", "status", "is-active",
}
ALLOWED_SERVICE_UNITS = {
    "dnsmasq.service",
    "smb.service",
    "nmb.service",
    "nftables.service",
    "NetworkManager.service",
    "systemd-networkd.service",
    "kea-dhcp4.service",
}
ALLOWED_PKG_RE = re.compile(r"^[a-z0-9][a-z0-9@._+\-]*$")
USERNAME_RE = re.compile(r"^[a-zA-Z0-9._-]{1,64}$")
IFACE_RE = re.compile(r"^[A-Za-z0-9_.:@-]{1,32}$")
CONN_RE = re.compile(r"^[^\n\r\t\x00]{1,128}$")


def log(msg: str) -> None:
    print(msg, flush=True)


def fail(msg: str) -> int:
    print(f"ERROR: {msg}", file=sys.stderr, flush=True)
    return 2


def _is_allowed_write_path(path: str) -> bool:
    return path in ALLOWED_WRITE_PATHS


def _validate_write(item: dict) -> str | None:
    if not isinstance(item, dict):
        return "entrada de escrita inválida"
    path = item.get("path")
    content = item.get("content")
    mode = item.get("mode", "0644")
    if not isinstance(path, str) or not _is_allowed_write_path(path):
        return f"caminho de escrita não permitido: {path!r}"
    if not isinstance(content, str):
        return "conteúdo de escrita inválido"
    limit = WRITE_SIZE_LIMITS.get(path, DEFAULT_WRITE_LIMIT)
    if len(content) > limit:
        return "conteúdo de escrita muito grande"
    if not isinstance(mode, str) or mode not in ALLOWED_MODES:
        return f"modo de arquivo não permitido: {mode!r}"
    extra = set(item.keys()) - {"path", "content", "mode"}
    if extra:
        return f"campos inesperados na escrita: {sorted(extra)}"
    if path == "/etc/dnsmasq.d/archserver-adblock.conf":
        return _validate_adblock_conf(content)
    return None


def _validate_adblock_conf(content: str) -> str | None:
    """Strict format check: comments, blank lines and address=/domain/0.0.0.0 only."""
    if "\x00" in content:
        return "conteúdo do adblock contém NUL"
    lines = content.split("\n")
    if len(lines) > ADBLOCK_MAX_LINES:
        return "adblock: número de linhas excede o limite"
    for line in lines:
        if not line or line.startswith("#"):
            continue
        if ADDRESS_LINE_RE.match(line):
            continue
        return f"adblock: linha não permitida no conf: {line[:80]!r}"
    return None


def _validate_command(cmd: list) -> str | None:
    if not isinstance(cmd, list) or not cmd or not all(isinstance(x, str) for x in cmd):
        return "comando inválido"
    if any("\n" in x or "\r" in x or "\x00" in x for x in cmd):
        return "comando contém caracteres inválidos"
    prog = cmd[0]

    if prog == "dnsmasq":
        # ["dnsmasq", "--test", "--conf-file=/etc/dnsmasq.d/archserver-dhcp.conf"]
        # ["dnsmasq", "--test", "--conf-file=/etc/dnsmasq.d/archserver-adblock.conf"]
        if len(cmd) == 3 and cmd[1] == "--test" and cmd[2] in {
            "--conf-file=/etc/dnsmasq.d/archserver-dhcp.conf",
            "--conf-file=/etc/dnsmasq.d/archserver-adblock.conf",
        }:
            return None
        return "comando dnsmasq não permitido"

    if prog == "testparm":
        # ["testparm", "-s", "/etc/samba/smb.conf"]
        if len(cmd) == 3 and cmd[1] == "-s" and cmd[2] == "/etc/samba/smb.conf":
            return None
        return "comando testparm não permitido"

    if prog == "nft":
        # ["nft", "-c", "-f", "/etc/nftables.conf"]
        if len(cmd) == 4 and cmd[1] == "-c" and cmd[2] == "-f" and cmd[3] == "/etc/nftables.conf":
            return None
        return "comando nft não permitido"

    if prog == "systemctl":
        # ["systemctl", "status", SERVICE, "--no-pager", "-l"]
        # ["systemctl", "is-active", SERVICE]
        # ["systemctl", "enable", "--now", SERVICE]
        # ["systemctl", "restart", SERVICE]
        if len(cmd) == 3 and cmd[1] in {"start", "stop", "restart", "enable", "disable", "is-active"} and cmd[2] in ALLOWED_SERVICE_UNITS:
            return None
        if len(cmd) == 4 and cmd[1] == "enable" and cmd[2] == "--now" and cmd[3] in ALLOWED_SERVICE_UNITS:
            return None
        if len(cmd) == 5 and cmd[1] == "status" and cmd[2] in ALLOWED_SERVICE_UNITS and cmd[3] == "--no-pager" and cmd[4] == "-l":
            return None
        return "comando systemctl não permitido"

    if prog == "smbpasswd":
        # ["smbpasswd", "-s", "-a", username] / ["smbpasswd", "-s", username]
        # ["smbpasswd", "-x", username] / ["smbpasswd", "-e", username] / ["smbpasswd", "-d", username]
        if len(cmd) == 3 and cmd[1] in {"-x", "-e", "-d"} and USERNAME_RE.fullmatch(cmd[2]):
            return None
        if len(cmd) == 3 and cmd[1] == "-s" and USERNAME_RE.fullmatch(cmd[2]):
            return None
        if len(cmd) == 4 and cmd[1] == "-s" and cmd[2] == "-a" and USERNAME_RE.fullmatch(cmd[3]):
            return None
        return "comando smbpasswd não permitido"

    if prog == "pacman":
        # ["pacman", "-S", "--needed", pkg...]
        if len(cmd) >= 4 and cmd[1] == "-S" and cmd[2] == "--needed":
            pkgs = cmd[3:]
            if pkgs and all(ALLOWED_PKG_RE.fullmatch(p) for p in pkgs):
                return None
        return "comando pacman não permitido"

    if prog == "nmcli":
        # allow only specific forms used by network module
        if len(cmd) == 5 and cmd[1:4] == ["-t", "connection", "show"] and CONN_RE.fullmatch(cmd[4]):
            return None
        if len(cmd) >= 6 and cmd[1:3] == ["connection", "modify"] and CONN_RE.fullmatch(cmd[3]):
            # allow only known keys/values format (key value pairs)
            rest = cmd[4:]
            if len(rest) % 2 == 0:
                allowed_keys = {"ipv4.method", "ipv4.addresses", "ipv4.gateway", "ipv4.dns", "ipv6.method", "ipv6.addresses", "ipv6.gateway", "ipv6.dns"}
                keys = rest[0::2]
                vals = rest[1::2]
                ok = True
                for k, v in zip(keys, vals):
                    if k not in allowed_keys or not isinstance(v, str) or len(v) > 128 or any(c in v for c in "\n\r\x00"):
                        ok = False
                        break
                    if k.endswith(".method"):
                        allowed_methods = {"auto", "manual", "disabled", "link-local", "shared", "ignore", "dhcp"}
                        if v not in allowed_methods:
                            ok = False
                            break
                    elif k.endswith(".addresses"):
                        # empty or CIDR-like tokens
                        if v != "" and not re.fullmatch(r"[0-9a-fA-F:./,%\- ]{1,128}", v):
                            ok = False
                            break
                    elif k.endswith(".gateway") or k.endswith(".dns"):
                        if v != "" and not re.fullmatch(r"[0-9a-fA-F:.,%\- ]{0,128}", v):
                            ok = False
                            break
                if ok and all(k in allowed_keys for k in keys):
                    return None
            return "comando nmcli modify não permitido"
        if len(cmd) == 4 and cmd[1:3] == ["connection", "up"] and CONN_RE.fullmatch(cmd[3]):
            return None
        if len(cmd) == 6 and cmd[1] == "-f" and cmd[2] == "IP4,IP6,GENERAL" and cmd[3:5] == ["device", "show"] and IFACE_RE.fullmatch(cmd[5]):
            return None
        return "comando nmcli não permitido"

    return f"programa não permitido: {prog}"


def _validate_plan(plan: dict) -> str | None:
    if not isinstance(plan, dict):
        return "plano inválido"
    allowed_keys = {"title", "description", "commands", "writes", "requires_root", "backup_paths", "risk", "restore_on_failure", "command_inputs"}
    extra = set(plan.keys()) - allowed_keys
    if extra:
        return f"campos inesperados no plano: {sorted(extra)}"

    if not isinstance(plan.get("title", ""), str) or not isinstance(plan.get("description", ""), str):
        return "título/descrição inválidos"
    if plan.get("risk") not in {"low", "medium", "high"}:
        return "nível de risco inválido"
    if not isinstance(plan.get("requires_root", True), bool):
        return "requires_root inválido"
    if not isinstance(plan.get("restore_on_failure", True), bool):
        return "restore_on_failure inválido"

    writes = plan.get("writes", []) or []
    if not isinstance(writes, list):
        return "writes inválido"
    for item in writes:
        err = _validate_write(item)
        if err:
            return err

    backups = plan.get("backup_paths", []) or []
    if not isinstance(backups, list) or not all(isinstance(p, str) for p in backups):
        return "backup_paths inválido"
    for p in backups:
        if p not in ALLOWED_BACKUP_PATHS:
            return f"backup path não permitido: {p!r}"

    commands = plan.get("commands", []) or []
    if not isinstance(commands, list):
        return "commands inválido"
    for cmd in commands:
        err = _validate_command(cmd)
        if err:
            return err

    inputs = plan.get("command_inputs", []) or []
    if not isinstance(inputs, list):
        return "command_inputs inválido"
    if inputs and len(inputs) != len(commands):
        return "command_inputs deve ter o mesmo tamanho de commands"
    for inp in inputs:
        if inp is not None and not isinstance(inp, str):
            return "entrada de comando inválida"
        if isinstance(inp, str) and len(inp) > 4096:
            return "entrada de comando muito grande"

    return None


def backup_path(path: str, backup_dir: str) -> str | None:
    if not os.path.exists(path):
        return None
    name = path.lstrip("/").replace("/", "__")
    dest = os.path.join(backup_dir, name)
    shutil.copy2(path, dest)
    return dest


def restore_backups(backups: dict[str, str]) -> list[str]:
    restored = []
    for original, backup in backups.items():
        if backup and os.path.exists(backup):
            os.makedirs(os.path.dirname(original), exist_ok=True)
            shutil.copy2(backup, original)
            restored.append(original)
    return restored


def run_cmd(cmd: list[str], input_text: str | None = None) -> tuple[int, str, str]:
    proc = subprocess.run(cmd, text=True, capture_output=True, input=input_text)
    return proc.returncode, proc.stdout, proc.stderr


def main() -> int:
    parser = argparse.ArgumentParser(description="ArchServer privileged helper (runs only validated plans)")
    parser.add_argument("--apply", action="store_true", help="Apply the validated plan received on stdin")
    parser.add_argument(
        "--probe",
        action="store_true",
        help="Authorization probe: exits 0 immediately, reads nothing and executes nothing",
    )
    args = parser.parse_args()

    # Probe is used by the GUI to request/refresh Polkit authorization once.
    # It must stay a strict no-op: no stdin read, no validation, no write, no command.
    if args.probe:
        log("ArchServer helper probe OK (nenhuma operação executada).")
        return 0

    payload = sys.stdin.read().strip()
    if not payload:
        return fail("No plan received")
    try:
        plan = json.loads(payload)
    except Exception as e:
        return fail(f"Invalid plan: {e}")

    err = _validate_plan(plan)
    if err:
        return fail(f"Plano rejeitado: {err}")

    # Redact sensitive inputs before logging
    redacted = dict(plan)
    if redacted.get("command_inputs"):
        redacted["command_inputs"] = ["***REDACTED***" if v is not None else None for v in redacted["command_inputs"]]
    log("ArchServer helper received validated plan:")
    log(json.dumps(redacted, indent=2, ensure_ascii=False))

    if not args.apply:
        log("Dry mode: nothing applied.")
        return 0

    # Only apply when explicitly invoked with --apply (pkexec flow).
    backup_dir = f"/var/lib/archserver/backups/{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    os.makedirs(backup_dir, exist_ok=True)
    backups: dict[str, str] = {}
    restore_on_failure = bool(plan.get("restore_on_failure", True))

    try:
        for path in plan.get("backup_paths", []) or []:
            b = backup_path(path, backup_dir)
            backups[path] = b or ""
            if b:
                log(f"BACKUP: {path} -> {b}")
            else:
                log(f"BACKUP: {path} (arquivo não existia, sem backup)")

        for item in plan.get("writes", []) or []:
            path = item["path"]
            content = item.get("content", "")
            mode = item.get("mode", "0644")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            os.chmod(path, int(mode, 8))
            log(f"WRITE: {path} (mode {mode})")

        inputs = plan.get("command_inputs", []) or []
        for idx, cmd in enumerate(plan.get("commands", []) or []):
            log(f"RUN: {' '.join(cmd)}")
            inp = inputs[idx] if idx < len(inputs) else None
            if inp is not None:
                log("  (stdin fornecido de forma segura; não exibido)")
            code, out, err_out = run_cmd(cmd, input_text=inp)
            if out.strip():
                log(out.rstrip())
            if err_out.strip():
                log(err_out.rstrip())
            if code != 0:
                log(f"ERROR: comando falhou com código {code}")
                if restore_on_failure and backups:
                    restored = restore_backups(backups)
                    if restored:
                        log("RESTORE: backups restaurados para: " + ", ".join(restored))
                    else:
                        log("RESTORE: nenhum arquivo precisou ser restaurado")
                return code

        log("OK: plano aplicado com sucesso.")
        return 0
    except Exception as e:
        log(f"ERROR: {e}")
        if restore_on_failure and backups:
            restored = restore_backups(backups)
            if restored:
                log("RESTORE: backups restaurados para: " + ", ".join(restored))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
