from __future__ import annotations

import os
import tempfile

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from archserver.core.dependencies import check_dependencies, missing_packages, build_install_plan
from archserver.core.privileged import run_plan_privileged
from archserver.core.system import is_root, run, which
from archserver.ui import theme
from archserver.services.samba import (
    DEPENDENCIES,
    SMB_CONF,
    SMB_SERVICE,
    SambaShare,
    build_samba_plan,
    build_samba_user_plan,
    check_conflicts,
    generate_smb_conf,
    get_samba_status,
    list_local_groups,
    list_local_users,
    list_samba_users,
    parse_managed_shares,
    validate_share,
)


class SambaPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._shares: list[SambaShare] = []
        self._current_index: int = -1

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(14)

        title = QLabel("Samba")
        title.setObjectName("pageTitle")
        hint = QLabel(
            "Gerencie compartilhamentos Samba. Nada é aplicado sem confirmação e privilégios. "
            "Veto files controla visibilidade/acesso pelo compartilhamento (não substitui permissões do sistema)."
        )
        hint.setObjectName("muted")
        hint.setWordWrap(True)

        # Status
        status_card = QFrame(); status_card.setObjectName("card")
        status_l = QVBoxLayout(status_card)
        status_l.setContentsMargins(18, 18, 18, 18)
        status_l.setSpacing(6)
        stitle = QLabel("Status")
        stitle.setObjectName("cardTitle")
        self.dep_label = QLabel("Dependência: verificando...")
        self.svc_label = QLabel("Serviço: verificando...")
        self.cfg_label = QLabel("Configuração: verificando...")
        self.valid_label = QLabel("Validação: pendente")
        for w in [self.dep_label, self.svc_label, self.cfg_label, self.valid_label]:
            w.setObjectName("muted")
        sbtns = QHBoxLayout()
        self.refresh_status_btn = QPushButton("Atualizar status")
        self.refresh_status_btn.setObjectName("secondary")
        self.refresh_status_btn.clicked.connect(self.refresh_status)
        self.install_dep_btn = QPushButton("Instalar dependência (pacman)")
        self.install_dep_btn.setObjectName("secondary")
        self.install_dep_btn.clicked.connect(self.offer_install_dependency)
        self.load_conf_btn = QPushButton("Carregar shares do smb.conf")
        self.load_conf_btn.setObjectName("secondary")
        self.load_conf_btn.clicked.connect(self.load_existing_shares)
        sbtns.addWidget(self.refresh_status_btn)
        sbtns.addWidget(self.install_dep_btn)
        sbtns.addWidget(self.load_conf_btn)
        sbtns.addStretch(1)
        status_l.addWidget(stitle)
        status_l.addWidget(self.dep_label)
        status_l.addWidget(self.svc_label)
        status_l.addWidget(self.cfg_label)
        status_l.addWidget(self.valid_label)
        status_l.addLayout(sbtns)

        # Shares editor
        shares_card = QFrame(); shares_card.setObjectName("card")
        shares_l = QHBoxLayout(shares_card)
        shares_l.setContentsMargins(18, 18, 18, 18)
        shares_l.setSpacing(14)

        left = QVBoxLayout()
        left_title = QLabel("Compartilhamentos (gerenciados pelo ArchServer)")
        left_title.setObjectName("cardTitle")
        self.share_list = QListWidget()
        self.share_list.currentRowChanged.connect(self.on_select_share)
        lbtns = QHBoxLayout()
        self.add_btn = QPushButton("Novo")
        self.add_btn.setObjectName("secondary")
        self.add_btn.clicked.connect(self.add_share)
        self.remove_btn = QPushButton("Remover")
        self.remove_btn.setObjectName("secondary")
        self.remove_btn.clicked.connect(self.remove_share)
        lbtns.addWidget(self.add_btn)
        lbtns.addWidget(self.remove_btn)
        left.addWidget(left_title)
        left.addWidget(self.share_list, 1)
        left.addLayout(lbtns)

        right = QFormLayout()
        right.setSpacing(8)
        self.name = QLineEdit()
        self.comment = QLineEdit()
        self.path = QLineEdit(); self.path.setPlaceholderText("/srv/samba/compartilhado")
        self.public = QCheckBox("Acesso público (guest ok)")
        self.read_only = QCheckBox("Somente leitura")
        self.browseable = QCheckBox("Visível na rede (browseable)")
        self.browseable.setChecked(True)
        self.valid_users = QLineEdit(); self.valid_users.setPlaceholderText("usuários separados por vírgula (ex.: joao,maria)")
        self.valid_groups = QLineEdit(); self.valid_groups.setPlaceholderText("grupos separados por vírgula (ex.: familia)")
        self.write_list = QLineEdit(); self.write_list.setPlaceholderText("usuários/grupos com escrita (ex.: joao,@familia)")
        self.veto_files = QLineEdit(); self.veto_files.setPlaceholderText("ex.: *.exe, *.tmp, pasta_privada")
        self.create_mask = QLineEdit("0664")
        self.dir_mask = QLineEdit("0775")
        self.apply_form_btn = QPushButton("Salvar alterações do compartilhamento")
        self.apply_form_btn.setObjectName("secondary")
        self.apply_form_btn.clicked.connect(self.apply_form_to_current)

        right.addRow("Nome", self.name)
        right.addRow("Descrição", self.comment)
        right.addRow("Caminho da pasta", self.path)
        right.addRow("", self.public)
        right.addRow("", self.read_only)
        right.addRow("", self.browseable)
        right.addRow("Usuários autorizados", self.valid_users)
        right.addRow("Grupos autorizados", self.valid_groups)
        right.addRow("Write list", self.write_list)
        right.addRow("Veto de arquivos/pastas", self.veto_files)
        right.addRow("Create mask", self.create_mask)
        right.addRow("Directory mask", self.dir_mask)
        right.addRow("", self.apply_form_btn)

        right_wrap = QWidget()
        right_wrap.setLayout(right)
        shares_l.addLayout(left, 1)
        shares_l.addWidget(right_wrap, 2)

        # Users card
        users_card = QFrame(); users_card.setObjectName("card")
        ul = QVBoxLayout(users_card)
        ul.setContentsMargins(18, 18, 18, 18)
        ul.setSpacing(8)
        utitle = QLabel("Usuários Samba (usuários Linux existentes)")
        utitle.setObjectName("cardTitle")
        unote = QLabel("O ArchServer não cria/remove usuários Linux. Aqui você só gerencia o acesso Samba de usuários já existentes.")
        unote.setObjectName("muted")
        unote.setWordWrap(True)
        urow = QHBoxLayout()
        self.user_combo = QComboBox(); self.user_combo.setEditable(True)
        self.refresh_users_btn = QPushButton("Atualizar usuários")
        self.refresh_users_btn.setObjectName("secondary")
        self.refresh_users_btn.clicked.connect(self.refresh_users)
        self.samba_users_btn = QPushButton("Listar usuários Samba")
        self.samba_users_btn.setObjectName("secondary")
        self.samba_users_btn.clicked.connect(self.show_samba_users)
        urow.addWidget(QLabel("Usuário Linux:"))
        urow.addWidget(self.user_combo, 1)
        urow.addWidget(self.refresh_users_btn)
        urow.addWidget(self.samba_users_btn)

        prow = QHBoxLayout()
        self.pass1 = QLineEdit(); self.pass1.setEchoMode(QLineEdit.EchoMode.Password); self.pass1.setPlaceholderText("Senha Samba")
        self.pass2 = QLineEdit(); self.pass2.setEchoMode(QLineEdit.EchoMode.Password); self.pass2.setPlaceholderText("Confirmar senha")
        prow.addWidget(self.pass1)
        prow.addWidget(self.pass2)

        abtns = QHBoxLayout()
        self.add_user_btn = QPushButton("Adicionar ao Samba / Definir senha")
        self.add_user_btn.setObjectName("secondary")
        self.add_user_btn.clicked.connect(self.add_samba_user)
        self.pass_user_btn = QPushButton("Alterar senha Samba")
        self.pass_user_btn.setObjectName("secondary")
        self.pass_user_btn.clicked.connect(self.change_samba_password)
        self.remove_user_btn = QPushButton("Remover do Samba")
        self.remove_user_btn.setObjectName("secondary")
        self.remove_user_btn.clicked.connect(self.remove_samba_user)
        abtns.addWidget(self.add_user_btn)
        abtns.addWidget(self.pass_user_btn)
        abtns.addWidget(self.remove_user_btn)
        abtns.addStretch(1)

        ul.addWidget(utitle)
        ul.addWidget(unote)
        ul.addLayout(urow)
        ul.addLayout(prow)
        ul.addLayout(abtns)

        # Preview / actions
        out_card = QFrame(); out_card.setObjectName("card")
        out_l = QVBoxLayout(out_card)
        out_l.setContentsMargins(18, 18, 18, 18)
        out_l.setSpacing(8)
        out_title = QLabel("Prévia / Resultado")
        out_title.setObjectName("cardTitle")
        arow = QHBoxLayout()
        self.validate_btn = QPushButton("Validar")
        self.validate_btn.setObjectName("secondary")
        self.validate_btn.clicked.connect(self.validate_all)
        self.preview_btn = QPushButton("Gerar prévia (não aplica)")
        self.preview_btn.clicked.connect(self.generate_preview)
        self.testparm_btn = QPushButton("Validar com testparm")
        self.testparm_btn.setObjectName("secondary")
        self.testparm_btn.clicked.connect(self.run_testparm_preview)
        self.apply_btn = QPushButton("Aplicar Samba (confirma + root)")
        self.apply_btn.clicked.connect(self.apply_plan)
        arow.addWidget(self.validate_btn)
        arow.addWidget(self.preview_btn)
        arow.addWidget(self.testparm_btn)
        arow.addWidget(self.apply_btn)
        arow.addStretch(1)
        self.output = QTextBrowser()
        self.output.setObjectName("output")
        self.output.setMinimumHeight(220)
        self.output.setPlainText("Gere uma prévia para ver o smb.conf que será aplicado. Nada é aplicado automaticamente.")
        out_l.addWidget(out_title)
        out_l.addLayout(arow)
        out_l.addWidget(self.output)

        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addWidget(status_card)
        layout.addWidget(shares_card)
        layout.addWidget(users_card)
        layout.addWidget(out_card, 1)

        self.refresh_status()
        self.refresh_users()
        self.load_existing_shares(silent=True)

    # ---- helpers ----
    def _split(self, text: str) -> list[str]:
        return [t.strip() for t in text.replace(";", ",").split(",") if t.strip()]

    def _current_share_from_form(self) -> SambaShare:
        return SambaShare(
            name=self.name.text().strip(),
            comment=self.comment.text().strip(),
            path=self.path.text().strip(),
            read_only=self.read_only.isChecked(),
            browseable=self.browseable.isChecked(),
            guest_ok=self.public.isChecked(),
            valid_users=self._split(self.valid_users.text()),
            valid_groups=self._split(self.valid_groups.text()),
            write_list=self._split(self.write_list.text()),
            veto_files=self._split(self.veto_files.text()),
            create_mask=self.create_mask.text().strip() or "0664",
            directory_mask=self.dir_mask.text().strip() or "0775",
        )

    def _load_share_to_form(self, s: SambaShare | None) -> None:
        if s is None:
            for w in [self.name, self.comment, self.path, self.valid_users, self.valid_groups, self.write_list, self.veto_files]:
                w.clear()
            self.create_mask.setText("0664")
            self.dir_mask.setText("0775")
            self.public.setChecked(False)
            self.read_only.setChecked(False)
            self.browseable.setChecked(True)
            return
        self.name.setText(s.name)
        self.comment.setText(s.comment)
        self.path.setText(s.path)
        self.public.setChecked(s.guest_ok)
        self.read_only.setChecked(s.read_only)
        self.browseable.setChecked(s.browseable)
        self.valid_users.setText(", ".join(s.valid_users))
        self.valid_groups.setText(", ".join(s.valid_groups))
        self.write_list.setText(", ".join(s.write_list))
        self.veto_files.setText(", ".join(s.veto_files))
        self.create_mask.setText(s.create_mask)
        self.dir_mask.setText(s.directory_mask)

    def _refresh_share_list(self) -> None:
        self.share_list.clear()
        for s in self._shares:
            label = f"{s.name}  —  {s.path or '(sem caminho)'}"
            QListWidgetItem(label, self.share_list)

    # ---- status ----
    def refresh_status(self) -> None:
        statuses = check_dependencies(DEPENDENCIES)
        missing = missing_packages(statuses)
        if missing:
            self.dep_label.setText(f"Dependência: FALTANDO ({', '.join(missing)})")
            self.dep_label.setStyleSheet(theme.status("warn"))
        else:
            self.dep_label.setText("Dependência: samba presente")
            self.dep_label.setStyleSheet(theme.status("ok"))
        st = get_samba_status()
        svc = st.get("service", "desconhecido")
        cfg = st.get("config", "ausente")
        self.svc_label.setText(f"Serviço ({SMB_SERVICE}): {svc}")
        self.svc_label.setStyleSheet(theme.status("ok") if svc == "active" else theme.status("neutral"))
        self.cfg_label.setText(f"Configuração ({SMB_CONF}): {cfg}")
        self.cfg_label.setStyleSheet(theme.status("ok") if cfg == "presente" else theme.status("neutral"))

    def load_existing_shares(self, silent: bool = False) -> None:
        shares = parse_managed_shares()
        if not shares and not silent:
            QMessageBox.information(self, "Samba", "Nenhum bloco gerenciado pelo ArchServer foi encontrado no smb.conf.")
        if shares:
            self._shares = shares
            self._refresh_share_list()
            self.share_list.setCurrentRow(0)
            if not silent:
                self.output.setPlainText(f"Carregados {len(shares)} compartilhamento(s) do bloco gerenciado do ArchServer.")

    # ---- shares CRUD ----
    def add_share(self) -> None:
        s = SambaShare(name="novo_compartilhamento", path="/srv/samba/novo", browseable=True)
        self._shares.append(s)
        self._refresh_share_list()
        self.share_list.setCurrentRow(len(self._shares) - 1)

    def remove_share(self) -> None:
        idx = self.share_list.currentRow()
        if idx < 0 or idx >= len(self._shares):
            return
        name = self._shares[idx].name
        if QMessageBox.question(self, "Remover compartilhamento", f"Remover '{name}' da configuração? (A pasta/arquivos NÃO serão apagados.)") != QMessageBox.StandardButton.Yes:
            return
        self._shares.pop(idx)
        self._refresh_share_list()
        self._load_share_to_form(self._shares[0] if self._shares else None)
        if self._shares:
            self.share_list.setCurrentRow(min(idx, len(self._shares) - 1))

    def on_select_share(self, row: int) -> None:
        self._current_index = row
        if 0 <= row < len(self._shares):
            self._load_share_to_form(self._shares[row])
        else:
            self._load_share_to_form(None)

    def apply_form_to_current(self) -> None:
        idx = self.share_list.currentRow()
        if idx < 0 or idx >= len(self._shares):
            QMessageBox.warning(self, "Compartilhamento", "Selecione ou crie um compartilhamento primeiro.")
            return
        self._shares[idx] = self._current_share_from_form()
        self._refresh_share_list()
        self.share_list.setCurrentRow(idx)
        self.output.setPlainText("Alterações do compartilhamento salvas na lista (ainda não aplicadas no sistema). Gere a prévia para revisar.")

    # ---- validation/preview/apply ----
    def _collect_validation(self) -> tuple[bool, list[str], list[str]]:
        errors: list[str] = []
        warnings: list[str] = []
        names: set[str] = set()
        if not self._shares:
            warnings.append("Nenhum compartilhamento definido. Aplicar irá manter só o bloco gerenciado vazio.")
        for i, s in enumerate(self._shares, start=1):
            r = validate_share(s, existing_names=names)
            names.add(s.name.strip())
            for e in r.errors:
                errors.append(f"[{s.name or f'share {i}'}] {e}")
            for w in r.warnings:
                warnings.append(f"[{s.name or f'share {i}'}] {w}")
        for w in check_conflicts():
            warnings.append(w)
        return (len(errors) == 0, errors, warnings)

    def validate_all(self) -> bool:
        ok, errors, warnings = self._collect_validation()
        if ok:
            self.valid_label.setText("Validação: OK")
            self.valid_label.setStyleSheet(theme.status("ok"))
        else:
            self.valid_label.setText("Validação: erros encontrados")
            self.valid_label.setStyleSheet(theme.status("danger"))
        lines = []
        if errors:
            lines.append("ERROS:")
            lines.extend(f"- {e}" for e in errors)
        if warnings:
            lines.append("AVISOS:")
            lines.extend(f"- {w}" for w in warnings)
        if not lines:
            lines.append("Validação OK.")
        self.output.setPlainText("\n".join(lines))
        return ok

    def generate_preview(self) -> None:
        ok, errors, warnings = self._collect_validation()
        if not ok:
            self.validate_all()
            return
        content = generate_smb_conf(self._shares)
        plan = build_samba_plan(self._shares)
        parts = [
            "PRÉVIA (nenhuma alteração aplicada)",
            f"Arquivo: {SMB_CONF}",
            f"Serviço: {SMB_SERVICE}",
            f"Compartilhamentos: {len(self._shares)}",
            "",
            "Comandos (somente após confirmação + root):",
            *[f"- {' '.join(c)}" for c in plan.commands],
        ]
        if warnings:
            parts += ["", "AVISOS:"] + [f"- {w}" for w in warnings]
        parts += [
            "",
            "Conteúdo do smb.conf (gerado):",
            "----------------------------------------",
            content.rstrip(),
            "----------------------------------------",
        ]
        self.output.setPlainText("\n".join(parts))
        self.valid_label.setText("Validação: OK (prévia gerada)")
        self.valid_label.setStyleSheet(theme.status("ok"))

    def run_testparm_preview(self) -> None:
        ok, errors, warnings = self._collect_validation()
        if not ok:
            self.validate_all()
            return
        if not which("testparm"):
            self.output.setPlainText("testparm não encontrado. Instale o pacote 'samba' para validar a configuração.")
            return
        content = generate_smb_conf(self._shares)
        tmp = os.path.join(tempfile.gettempdir(), "archserver-smb-preview.conf")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(content)
        res = run(["testparm", "-s", tmp])
        lines = [f"$ testparm -s {tmp}", "", res.stdout.rstrip() or res.stderr.rstrip()]
        if res.ok:
            lines.insert(0, "testparm: OK")
        else:
            lines.insert(0, "testparm: ERRO")
        if warnings:
            lines += ["", "AVISOS:"] + [f"- {w}" for w in warnings]
        self.output.setPlainText("\n".join(lines))

    def offer_install_dependency(self) -> None:
        statuses = check_dependencies(DEPENDENCIES)
        missing = missing_packages(statuses)
        if not missing:
            QMessageBox.information(self, "Dependências", "As dependências do Samba já estão instaladas.")
            self.refresh_status()
            return
        plan = build_install_plan(missing)
        msg = (
            "Os seguintes pacotes são necessários para o módulo Samba:\n\n"
            + "\n".join([f"- {s.dependency.package}: {s.dependency.reason}" for s in statuses if not s.installed])
            + "\n\nSerá executado (somente se você confirmar):\n"
            + " ".join(plan.command)
            + "\n\nNenhum pacote será instalado automaticamente. Deseja continuar?"
        )
        if QMessageBox.question(self, "Instalar dependências", msg) != QMessageBox.StandardButton.Yes:
            return
        from archserver.core.models import ActionPlan
        install_action = ActionPlan(
            title="Instalar dependências Samba",
            description="Instala pacotes necessários para o Samba (pacman).",
            commands=[plan.command],
            writes=[],
            requires_root=True,
            risk="medium",
            restore_on_failure=False,
        )
        self._run_action(install_action, success_msg="Instalação concluída (veja o resultado).", refresh=True)

    def apply_plan(self) -> None:
        ok, errors, warnings = self._collect_validation()
        if not ok:
            self.validate_all()
            QMessageBox.warning(self, "Validação", "Corrija os erros antes de aplicar.")
            return

        statuses = check_dependencies(DEPENDENCIES)
        missing = missing_packages(statuses)
        if missing:
            QMessageBox.warning(self, "Dependência ausente", f"Instale primeiro: {', '.join(missing)}")
            return

        # optional testparm pre-check on temp file
        if which("testparm"):
            content = generate_smb_conf(self._shares)
            tmp = os.path.join(tempfile.gettempdir(), "archserver-smb-preview.conf")
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(content)
            res = run(["testparm", "-s", tmp])
            if not res.ok:
                self.output.setPlainText("testparm reprovou a configuração. Corrija antes de aplicar.\n\n" + (res.stdout or res.stderr))
                QMessageBox.warning(self, "testparm", "A configuração não passou no testparm. Veja a saída.")
                return

        plan = build_samba_plan(self._shares)
        preview = generate_smb_conf(self._shares)
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Question)
        msg.setWindowTitle("Confirmar aplicação do Samba")
        msg.setText("Aplicar a configuração Samba agora?")
        msg.setInformativeText(
            f"Arquivo: {SMB_CONF}\nServiço: {SMB_SERVICE}\n\n"
            "Será feito backup (se existir), gravado smb.conf (bloco gerenciado), validado com testparm e o serviço será habilitado/reiniciado.\n"
            "Nada será feito sem sua confirmação e senha de administrador."
        )
        msg.setDetailedText(preview)
        msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        msg.setDefaultButton(QMessageBox.StandardButton.No)
        if msg.exec() != QMessageBox.StandardButton.Yes:
            return
        self._run_action(plan, success_msg="Samba aplicado. Verifique o status/resultado abaixo.", refresh=True)

    # ---- users ----
    def refresh_users(self) -> None:
        self.user_combo.clear()
        for u in list_local_users():
            self.user_combo.addItem(u)

    def show_samba_users(self) -> None:
        users = list_samba_users()
        if not users:
            # try to give helpful info
            if not which("pdbedit"):
                self.output.setPlainText("pdbedit não encontrado (samba pode não estar instalado). Não foi possível listar usuários Samba.")
            else:
                self.output.setPlainText("Nenhum usuário Samba encontrado (ou sem permissão para listar).")
            return
        self.output.setPlainText("Usuários Samba:\n" + "\n".join(f"- {u}" for u in users))

    def _selected_user(self) -> str:
        return self.user_combo.currentText().strip()

    def _ask_password(self) -> str | None:
        p1 = self.pass1.text()
        p2 = self.pass2.text()
        if not p1:
            QMessageBox.warning(self, "Senha", "Informe a senha Samba.")
            return None
        if p1 != p2:
            QMessageBox.warning(self, "Senha", "As senhas não conferem.")
            return None
        return p1

    def add_samba_user(self) -> None:
        user = self._selected_user()
        if not user:
            return
        password = self._ask_password()
        if password is None:
            return
        if QMessageBox.question(self, "Adicionar usuário Samba", f"Adicionar '{user}' ao Samba e definir senha? (O usuário Linux deve existir; não será criado.)") != QMessageBox.StandardButton.Yes:
            return
        try:
            plan = build_samba_user_plan("add", user, password=password)
        except Exception as e:
            QMessageBox.warning(self, "Erro", str(e))
            return
        self._run_action(plan, success_msg=f"Usuário '{user}' adicionado/atualizado no Samba.", refresh=False)
        self.pass1.clear(); self.pass2.clear()

    def change_samba_password(self) -> None:
        user = self._selected_user()
        if not user:
            return
        password = self._ask_password()
        if password is None:
            return
        if QMessageBox.question(self, "Alterar senha Samba", f"Alterar senha Samba de '{user}'?") != QMessageBox.StandardButton.Yes:
            return
        try:
            plan = build_samba_user_plan("passwd", user, password=password)
        except Exception as e:
            QMessageBox.warning(self, "Erro", str(e))
            return
        self._run_action(plan, success_msg=f"Senha Samba de '{user}' alterada.", refresh=False)
        self.pass1.clear(); self.pass2.clear()

    def remove_samba_user(self) -> None:
        user = self._selected_user()
        if not user:
            return
        if QMessageBox.question(self, "Remover usuário Samba", f"Remover '{user}' do Samba? (O usuário Linux NÃO será removido.)") != QMessageBox.StandardButton.Yes:
            return
        try:
            plan = build_samba_user_plan("remove", user)
        except Exception as e:
            QMessageBox.warning(self, "Erro", str(e))
            return
        self._run_action(plan, success_msg=f"Usuário '{user}' removido do Samba.", refresh=False)

    # ---- action runner ----
    def _run_action(self, plan, success_msg: str, refresh: bool = False) -> None:
        res = run_plan_privileged(plan)
        out = []
        out.append(f"Comando: {'pkexec (pediu senha)' if not is_root() else 'execução direta (root)'}")
        out.append(f"Código de saída: {res.returncode}")
        out.append("")
        if res.stdout.strip():
            out.append("SAÍDA:")
            out.append(res.stdout.rstrip())
        if res.stderr.strip():
            out.append("ERROS:")
            out.append(res.stderr.rstrip())
        if res.returncode == 0:
            out.append("")
            out.append(success_msg)
        else:
            out.append("")
            out.append("Falha. Se o backup foi restaurado pelo helper, ele será indicado na saída acima.")
        self.output.setPlainText("\n".join(out))
        if refresh:
            self.refresh_status()
