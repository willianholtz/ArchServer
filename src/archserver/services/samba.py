from __future__ import annotations

import os
import pwd
import grp
import re
from dataclasses import dataclass, field

from archserver.core.models import ActionPlan, Dependency
from archserver.core.system import run, which


DEPENDENCIES = [
    Dependency(
        package="samba",
        reason="Fornece smbd/nmbd/smbpasswd/testparm para compartilhamento SMB.",
        required_for="Samba",
        kind="package",
        command="smbd",
    ),
]

SMB_CONF = "/etc/samba/smb.conf"
SMB_SERVICE = "smb.service"
NMB_SERVICE = "nmb.service"
MARK_START = "# BEGIN ARCHSERVER MANAGED SHARES"
MARK_END = "# END ARCHSERVER MANAGED SHARES"


@dataclass
class SambaShare:
    name: str = ""
    comment: str = ""
    path: str = ""
    read_only: bool = False
    browseable: bool = True
    guest_ok: bool = False
    valid_users: list[str] = field(default_factory=list)
    valid_groups: list[str] = field(default_factory=list)
    write_list: list[str] = field(default_factory=list)
    veto_files: list[str] = field(default_factory=list)
    create_mask: str = "0664"
    directory_mask: str = "0775"


@dataclass
class ValidationResult:
    ok: bool
    errors: list[str]
    warnings: list[str]


def get_samba_status() -> dict[str, str]:
    status = {
        "installed": "não",
        "service": "desconhecido",
        "config": "ausente",
        "conf_path": SMB_CONF,
    }
    status["installed"] = "sim" if which("smbd") else "não"
    if os.path.exists(SMB_CONF):
        status["config"] = "presente"
    if which("systemctl"):
        r = run(["systemctl", "is-active", SMB_SERVICE])
        status["service"] = r.stdout.strip() or "desconhecido"
    else:
        status["service"] = "systemctl indisponível"
    return status


def list_local_users() -> list[str]:
    users = []
    for u in pwd.getpwall():
        if u.pw_uid == 0 or u.pw_uid >= 1000:
            if u.pw_name not in {"nobody"}:
                users.append(u.pw_name)
    return sorted(set(users))


def list_local_groups() -> list[str]:
    names = []
    for g in grp.getgrall():
        if g.gr_gid == 0 or g.gr_gid >= 1000:
            names.append(g.gr_name)
    return sorted(set(names))


def list_samba_users() -> list[str]:
    """Read-only: list samba users via pdbedit if available."""
    if which("pdbedit"):
        r = run(["pdbedit", "-L"])
        if r.ok:
            users = []
            for line in r.stdout.splitlines():
                # format: username:uid:...
                if ":" in line:
                    users.append(line.split(":", 1)[0].strip())
                elif line.strip():
                    users.append(line.strip())
            return sorted(set(u for u in users if u))
    # fallback: parse /var/lib/samba/private/passdb.tdb not readable; try smbpasswd -L not standard
    return []


def _split_csv(value: str) -> list[str]:
    return [v.strip() for v in value.replace(";", ",").split(",") if v.strip()]


def validate_share(share: SambaShare, existing_names: set[str] | None = None) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []
    name = share.name.strip()
    path = share.path.strip()

    if not name:
        errors.append("Nome do compartilhamento é obrigatório.")
    elif not re.fullmatch(r"[A-Za-z0-9._ -]{1,32}", name):
        errors.append("Nome do compartilhamento inválido (use letras/números/._- e espaço, até 32 chars).")

    if not path:
        errors.append("Caminho da pasta é obrigatório.")
    elif not path.startswith("/"):
        errors.append("Caminho deve ser absoluto (começar com /).")
    elif not os.path.exists(path):
        warnings.append(f"Caminho '{path}' não existe no sistema. Crie a pasta antes de usar o compartilhamento (o ArchServer não cria/removerá pastas automaticamente).")
    elif not os.path.isdir(path):
        errors.append(f"Caminho '{path}' não é uma pasta.")

    if share.guest_ok and (share.valid_users or share.valid_groups):
        warnings.append("Acesso público (guest ok) com usuários/grupos definidos: verifique se é intencional.")

    for u in share.valid_users:
        u = u.strip()
        if not u:
            continue
        try:
            pwd.getpwnam(u)
        except KeyError:
            errors.append(f"Usuário Linux não encontrado: {u}")
    for g in share.valid_groups:
        g = g.strip()
        if not g:
            continue
        try:
            grp.getgrnam(g)
        except KeyError:
            errors.append(f"Grupo Linux não encontrado: {g}")

    for p in share.veto_files:
        p = p.strip()
        if not p:
            continue
        if "/" in p or "\\" in p:
            warnings.append(f"Padrão de veto '{p}' contém barra; prefira nomes/padrões simples (ex.: *.exe, pasta_privada).")

    if existing_names and name in existing_names:
        errors.append(f"Já existe um compartilhamento com nome '{name}'.")

    return ValidationResult(ok=len(errors) == 0, errors=errors, warnings=warnings)


def _format_veto_files(patterns: list[str]) -> str:
    clean = [p.strip() for p in patterns if p.strip()]
    if not clean:
        return ""
    # Samba veto files syntax uses / as separator
    return "/" + "/".join(clean) + "/"


def render_share_block(share: SambaShare) -> str:
    name = share.name.strip()
    lines = [f"[{name}]"]
    if share.comment.strip():
        lines.append(f"   comment = {share.comment.strip()}")
    lines.append(f"   path = {share.path.strip()}")
    lines.append(f"   browseable = {'yes' if share.browseable else 'no'}")
    lines.append(f"   read only = {'yes' if share.read_only else 'no'}")
    lines.append(f"   guest ok = {'yes' if share.guest_ok else 'no'}")
    users = [u.strip() for u in share.valid_users if u.strip()]
    groups = [f"@{g.strip()}" for g in share.valid_groups if g.strip()]
    if users or groups:
        lines.append(f"   valid users = {' '.join(users + groups)}")
    wl = [w.strip() for w in share.write_list if w.strip()]
    if wl:
        lines.append(f"   write list = {' '.join(wl)}")
    lines.append(f"   create mask = {share.create_mask.strip() or '0664'}")
    lines.append(f"   directory mask = {share.directory_mask.strip() or '0775'}")
    veto = _format_veto_files(share.veto_files)
    if veto:
        lines.append(f"   veto files = {veto}")
        lines.append("   delete veto files = no")
    return "\n".join(lines) + "\n"


def _base_global() -> str:
    return """[global]
   workgroup = WORKGROUP
   server string = ArchServer Samba
   map to guest = Bad User
   log file = /var/log/samba/%m.log
   max log size = 50
   server role = standalone server
"""


def generate_smb_conf(shares: list[SambaShare], existing_conf: str | None = None) -> str:
    managed = [MARK_START, "# Gerado pelo ArchServer — não edite este bloco manualmente", ""]
    for s in shares:
        managed.append(render_share_block(s).rstrip())
        managed.append("")
    managed.append(MARK_END)
    managed_block = "\n".join(managed).rstrip() + "\n"

    if existing_conf is None and os.path.exists(SMB_CONF):
        try:
            existing_conf = open(SMB_CONF, "r", encoding="utf-8", errors="replace").read()
        except Exception:
            existing_conf = None

    if not existing_conf:
        return _base_global() + "\n" + managed_block

    # Preserve existing config: replace or append managed block
    if MARK_START in existing_conf and MARK_END in existing_conf:
        pre = existing_conf.split(MARK_START)[0]
        post = existing_conf.split(MARK_END)[1]
        return pre.rstrip() + "\n\n" + managed_block + post.lstrip("\n")

    # If existing has no ArchServer block, append it (preserves external config)
    return existing_conf.rstrip() + "\n\n" + managed_block


def parse_managed_shares(conf_text: str | None = None) -> list[SambaShare]:
    """Parse only the ArchServer-managed block. Best-effort."""
    if conf_text is None:
        if not os.path.exists(SMB_CONF):
            return []
        try:
            conf_text = open(SMB_CONF, "r", encoding="utf-8", errors="replace").read()
        except Exception:
            return []
    if MARK_START not in conf_text or MARK_END not in conf_text:
        return []
    block = conf_text.split(MARK_START, 1)[1].split(MARK_END, 1)[0]
    shares: list[SambaShare] = []
    current: SambaShare | None = None
    for raw in block.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^\[(.+)\]$", line)
        if m:
            if current:
                shares.append(current)
            current = SambaShare(name=m.group(1).strip())
            continue
        if not current or "=" not in line:
            continue
        k, v = [x.strip() for x in line.split("=", 1)]
        kl = k.lower()
        if kl == "comment":
            current.comment = v
        elif kl == "path":
            current.path = v
        elif kl == "browseable":
            current.browseable = v.lower() == "yes"
        elif kl == "read only":
            current.read_only = v.lower() == "yes"
        elif kl == "guest ok":
            current.guest_ok = v.lower() == "yes"
        elif kl == "valid users":
            toks = v.split()
            current.valid_users = [t for t in toks if not t.startswith("@")]
            current.valid_groups = [t[1:] for t in toks if t.startswith("@")]
        elif kl == "write list":
            current.write_list = v.split()
        elif kl == "create mask":
            current.create_mask = v
        elif kl == "directory mask":
            current.directory_mask = v
        elif kl == "veto files":
            vv = v.strip().strip("/")
            current.veto_files = [x for x in vv.split("/") if x]
    if current:
        shares.append(current)
    return shares


def check_conflicts() -> list[str]:
    warnings = []
    if not os.path.exists(SMB_CONF):
        return warnings
    try:
        text = open(SMB_CONF, "r", encoding="utf-8", errors="replace").read()
    except Exception:
        return ["Não foi possível ler /etc/samba/smb.conf para verificar conflitos."]
    if MARK_START not in text:
        warnings.append("Existe /etc/samba/smb.conf sem bloco do ArchServer. O bloco gerenciado será ANEXADO (config externa preservada) e será feito backup antes de aplicar.")
    else:
        warnings.append("Existe bloco gerenciado do ArchServer em smb.conf; ele será substituído (com backup) e o restante do arquivo será preservado.")
    return warnings


def build_samba_plan(shares: list[SambaShare]) -> ActionPlan:
    content = generate_smb_conf(shares)
    return ActionPlan(
        title="Aplicar configuração Samba",
        description=(
            "Aplicar smb.conf gerenciado pelo ArchServer (bloco delimitado). "
            "Faz backup, valida com testparm e reinicia smbd somente após confirmação."
        ),
        commands=[
            ["testparm", "-s", SMB_CONF],
            ["systemctl", "enable", "--now", SMB_SERVICE],
            ["systemctl", "restart", SMB_SERVICE],
            ["systemctl", "status", SMB_SERVICE, "--no-pager", "-l"],
        ],
        writes=[{"path": SMB_CONF, "content": content, "mode": "0644"}],
        requires_root=True,
        backup_paths=[SMB_CONF],
        risk="medium",
        restore_on_failure=True,
    )


def build_samba_user_plan(action: str, username: str, password: str | None = None) -> ActionPlan:
    username = username.strip()
    if not username:
        raise ValueError("Usuário inválido")
    if action in {"add", "passwd"}:
        if not password:
            raise ValueError("Senha é obrigatória")
        # smbpasswd -s reads password twice from stdin
        stdin = f"{password}\n{password}\n"
        cmd = ["smbpasswd", "-s", "-a", username] if action == "add" else ["smbpasswd", "-s", username]
        desc = (
            f"Adicionar usuário '{username}' ao Samba e definir senha."
            if action == "add"
            else f"Alterar senha Samba do usuário '{username}'."
        )
        return ActionPlan(
            title=f"Usuário Samba: {action}",
            description=desc,
            commands=[cmd, ["smbpasswd", "-e", username]],
            command_inputs=[stdin, None],
            requires_root=True,
            backup_paths=[],
            risk="medium",
            restore_on_failure=False,
        )
    if action == "remove":
        cmd = ["smbpasswd", "-x", username]
        desc = f"Remover usuário '{username}' do Samba (não remove o usuário Linux)."
    elif action == "enable":
        cmd = ["smbpasswd", "-e", username]
        desc = f"Habilitar usuário Samba '{username}'."
    elif action == "disable":
        cmd = ["smbpasswd", "-d", username]
        desc = f"Desabilitar usuário Samba '{username}'."
    else:
        raise ValueError("Ação inválida")
    return ActionPlan(
        title=f"Usuário Samba: {action}",
        description=desc,
        commands=[cmd],
        command_inputs=[None],
        requires_root=True,
        backup_paths=[],
        risk="medium",
        restore_on_failure=False,
    )
