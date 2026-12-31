from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from archserver.core.dependencies import check_dependencies, missing_packages, build_install_plan
from archserver.core.privileged import run_plan_privileged
from archserver.core.system import is_root, list_network_interfaces
from archserver.ui import theme
from archserver.services.dhcp import (
    DEPENDENCIES,
    DNSMASQ_CONF_PATH,
    DNSMASQ_SERVICE,
    DhcpConfig,
    build_dhcp_plan,
    generate_dnsmasq_config,
    get_dhcp_status,
    validate_config,
)


class DhcpPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._last_plan = None
        self._last_validation_ok = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(14)

        title = QLabel("DHCP")
        title.setObjectName("pageTitle")
        hint = QLabel("Configure um servidor DHCP (dnsmasq). Nada é aplicado sem confirmação e privilégios.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)

        # Status card
        status_card = QFrame(); status_card.setObjectName("card")
        status_l = QVBoxLayout(status_card)
        status_l.setContentsMargins(18, 18, 18, 18)
        status_l.setSpacing(6)
        status_title = QLabel("Status")
        status_title.setObjectName("cardTitle")
        self.dep_label = QLabel("Dependência: verificando...")
        self.svc_label = QLabel("Serviço: verificando...")
        self.cfg_label = QLabel("Configuração: verificando...")
        self.valid_label = QLabel("Validação: pendente")
        for w in [self.dep_label, self.svc_label, self.cfg_label, self.valid_label]:
            w.setObjectName("muted")
        btns = QHBoxLayout()
        self.refresh_status_btn = QPushButton("Atualizar status")
        self.refresh_status_btn.setObjectName("secondary")
        self.refresh_status_btn.clicked.connect(self.refresh_status)
        self.install_dep_btn = QPushButton("Instalar dependência (pacman)")
        self.install_dep_btn.setObjectName("secondary")
        self.install_dep_btn.clicked.connect(self.offer_install_dependency)
        btns.addWidget(self.refresh_status_btn)
        btns.addWidget(self.install_dep_btn)
        btns.addStretch(1)
        status_l.addWidget(status_title)
        status_l.addWidget(self.dep_label)
        status_l.addWidget(self.svc_label)
        status_l.addWidget(self.cfg_label)
        status_l.addWidget(self.valid_label)
        status_l.addLayout(btns)

        # Form card
        form_card = QFrame(); form_card.setObjectName("card")
        form = QFormLayout(form_card)
        form.setContentsMargins(18, 18, 18, 18)
        form.setSpacing(10)

        self.iface = QComboBox()
        self.iface.setEditable(True)
        self.iface_refresh = QPushButton("Atualizar interfaces")
        self.iface_refresh.setObjectName("secondary")
        self.iface_refresh.clicked.connect(self._load_interfaces)
        iface_row = QHBoxLayout()
        iface_row.addWidget(self.iface, 1)
        iface_row.addWidget(self.iface_refresh)

        self.start = QLineEdit("192.168.1.100")
        self.end = QLineEdit("192.168.1.200")
        self.netmask = QLineEdit("255.255.255.0")
        self.gateway = QLineEdit("192.168.1.1")
        self.dns = QLineEdit("1.1.1.1")
        self.lease = QLineEdit("12h")
        self.domain = QLineEdit("")
        self.domain.setPlaceholderText("opcional (ex.: lan.local)")

        form.addRow("Interface", iface_row)
        form.addRow("IP inicial", self.start)
        form.addRow("IP final", self.end)
        form.addRow("Máscara de rede", self.netmask)
        form.addRow("Gateway", self.gateway)
        form.addRow("DNS", self.dns)
        form.addRow("Lease time", self.lease)
        form.addRow("Domínio local (opcional)", self.domain)

        actions = QHBoxLayout()
        self.validate_btn = QPushButton("Validar")
        self.validate_btn.setObjectName("secondary")
        self.validate_btn.clicked.connect(self.validate_form)
        self.preview_btn = QPushButton("Gerar prévia (não aplica)")
        self.preview_btn.clicked.connect(self.generate_preview)
        self.apply_btn = QPushButton("Aplicar DHCP (confirma + root)")
        self.apply_btn.clicked.connect(self.apply_plan)
        actions.addWidget(self.validate_btn)
        actions.addWidget(self.preview_btn)
        actions.addWidget(self.apply_btn)
        actions.addStretch(1)
        form.addRow("", actions)

        # Preview/output
        out_card = QFrame(); out_card.setObjectName("card")
        out_l = QVBoxLayout(out_card)
        out_l.setContentsMargins(18, 18, 18, 18)
        out_l.setSpacing(8)
        out_title = QLabel("Prévia / Resultado")
        out_title.setObjectName("cardTitle")
        self.output = QTextBrowser()
        self.output.setObjectName("output")
        self.output.setMinimumHeight(260)
        self.output.setPlainText("Gere uma prévia para ver o arquivo dnsmasq que será criado. Nada será aplicado automaticamente.")
        out_l.addWidget(out_title)
        out_l.addWidget(self.output)

        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addWidget(status_card)
        layout.addWidget(form_card)
        layout.addWidget(out_card, 1)

        self._load_interfaces()
        self.refresh_status()

    def _load_interfaces(self) -> None:
        current_data = self.iface.currentData() or self.iface.currentText().split()[0] if self.iface.currentText() else ""
        self.iface.clear()
        items = list_network_interfaces()
        if not items:
            self.iface.addItem("Nenhuma interface encontrada (digite manualmente)", "")
            return
        for it in items:
            label = f"{it['name']}  ({it.get('state') or 'desconhecido'}, {it.get('mac') or 'sem mac'})"
            self.iface.addItem(label, it["name"])
        if current_data:
            idx = self.iface.findData(current_data)
            if idx >= 0:
                self.iface.setCurrentIndex(idx)

    def _config(self) -> DhcpConfig:
        iface = self.iface.currentData()
        if not iface:
            # editable fallback: take first token
            iface = (self.iface.currentText() or "").strip().split()[0] if self.iface.currentText() else ""
        return DhcpConfig(
            interface=str(iface).strip(),
            range_start=self.start.text().strip(),
            range_end=self.end.text().strip(),
            netmask=self.netmask.text().strip(),
            gateway=self.gateway.text().strip(),
            dns=self.dns.text().strip(),
            lease_time=self.lease.text().strip(),
            domain=self.domain.text().strip(),
        )

    def refresh_status(self) -> None:
        statuses = check_dependencies(DEPENDENCIES)
        missing = missing_packages(statuses)
        if missing:
            self.dep_label.setText(f"Dependência: FALTANDO ({', '.join(missing)})")
            self.dep_label.setStyleSheet(theme.status("warn"))
        else:
            self.dep_label.setText("Dependência: dnsmasq/iproute2 presentes")
            self.dep_label.setStyleSheet(theme.status("ok"))

        st = get_dhcp_status()
        svc = st.get("service", "desconhecido")
        cfg = st.get("config", "ausente")
        self.svc_label.setText(f"Serviço ({DNSMASQ_SERVICE}): {svc}")
        self.svc_label.setStyleSheet(theme.status("ok") if svc == "active" else theme.status("neutral"))
        self.cfg_label.setText(f"Configuração ({DNSMASQ_CONF_PATH}): {cfg}")
        self.cfg_label.setStyleSheet(theme.status("ok") if cfg == "presente" else theme.status("neutral"))

    def validate_form(self) -> bool:
        config = self._config()
        result = validate_config(config)
        self._last_validation_ok = result.ok
        if result.ok:
            self.valid_label.setText("Validação: OK")
            self.valid_label.setStyleSheet(theme.status("ok"))
        else:
            self.valid_label.setText("Validação: erros encontrados")
            self.valid_label.setStyleSheet(theme.status("danger"))
        lines = []
        if result.errors:
            lines.append("ERROS:")
            for e in result.errors:
                lines.append(f"- {e}")
        if result.warnings:
            lines.append("AVISOS:")
            for w in result.warnings:
                lines.append(f"- {w}")
        if not lines:
            lines.append("Validação OK. Nenhum erro encontrado.")
        # show conflicts/validation in output (preview area) without applying
        self.output.setPlainText("\n".join(lines))
        return result.ok

    def generate_preview(self) -> None:
        config = self._config()
        result = validate_config(config)
        self._last_validation_ok = result.ok
        if not result.ok:
            self.validate_form()
            return
        plan = build_dhcp_plan(config)
        self._last_plan = plan
        content = generate_dnsmasq_config(config)
        parts = [
            "PRÉVIA (nenhuma alteração aplicada)",
            f"Arquivo: {DNSMASQ_CONF_PATH}",
            f"Serviço: {DNSMASQ_SERVICE}",
            f"Interface: {config.interface}",
            f"Faixa: {config.range_start} - {config.range_end}",
            f"Máscara: {config.netmask}",
            f"Gateway: {config.gateway}",
            f"DNS: {config.dns}",
            f"Lease: {config.lease_time}",
            f"Domínio: {config.domain or '(nenhum)'}",
            "",
            "Comandos (somente após confirmação + root):",
            *[f"- {' '.join(c)}" for c in plan.commands],
            "",
            "Conteúdo do arquivo:",
            "----------------------------------------",
            content.rstrip(),
            "----------------------------------------",
        ]
        if result.warnings:
            parts.insert(1, "AVISOS:")
            for i, w in enumerate(result.warnings, start=2):
                parts.insert(i, f"- {w}")
        self.output.setPlainText("\n".join(parts))
        self.valid_label.setText("Validação: OK (prévia gerada)")
        self.valid_label.setStyleSheet(theme.status("ok"))

    def offer_install_dependency(self) -> None:
        statuses = check_dependencies(DEPENDENCIES)
        missing = missing_packages(statuses)
        if not missing:
            QMessageBox.information(self, "Dependências", "As dependências do DHCP já estão instaladas.")
            self.refresh_status()
            return
        plan = build_install_plan(missing)
        msg = (
            "Os seguintes pacotes são necessários para o módulo DHCP:\n\n"
            + "\n".join([f"- {s.dependency.package}: {s.dependency.reason}" for s in statuses if not s.installed])
            + "\n\nSerá executado (somente se você confirmar):\n"
            + " ".join(plan.command)
            + "\n\nNenhum pacote será instalado automaticamente. Deseja continuar?"
        )
        if QMessageBox.question(self, "Instalar dependências", msg) != QMessageBox.StandardButton.Yes:
            return
        # build an ActionPlan for install
        from archserver.core.models import ActionPlan
        install_action = ActionPlan(
            title="Instalar dependências DHCP",
            description="Instala pacotes necessários para o DHCP (pacman).",
            commands=[plan.command],
            writes=[],
            requires_root=True,
            risk="medium",
            restore_on_failure=False,
        )
        self._run_action(install_action, success_msg="Instalação concluída (veja o resultado).", refresh=True)

    def apply_plan(self) -> None:
        config = self._config()
        result = validate_config(config)
        if not result.ok:
            self.validate_form()
            QMessageBox.warning(self, "Validação", "Corrija os erros antes de aplicar.")
            return

        statuses = check_dependencies(DEPENDENCIES)
        missing = missing_packages(statuses)
        if missing:
            QMessageBox.warning(self, "Dependência ausente", f"Instale primeiro: {', '.join(missing)}")
            return

        plan = build_dhcp_plan(config)
        self._last_plan = plan
        preview = generate_dnsmasq_config(config)

        confirm = QMessageBox(self)
        confirm.setIcon(QMessageBox.Icon.Question)
        confirm.setWindowTitle("Confirmar aplicação do DHCP")
        confirm.setText("Aplicar a configuração DHCP agora?")
        confirm.setInformativeText(
            f"Arquivo: {DNSMASQ_CONF_PATH}\nServiço: {DNSMASQ_SERVICE}\n\n"
            "Será feito backup (se existir), gravado o arquivo, validado com dnsmasq --test e o serviço será habilitado/reiniciado.\n"
            "Nada será feito sem sua confirmação e senha de administrador."
        )
        confirm.setDetailedText(preview)
        confirm.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        confirm.setDefaultButton(QMessageBox.StandardButton.No)
        if confirm.exec() != QMessageBox.StandardButton.Yes:
            return

        self._run_action(plan, success_msg="DHCP aplicado. Verifique o status/resultado abaixo.", refresh=True)

    def _run_action(self, plan, success_msg: str, refresh: bool = False) -> None:
        # Confirmation already done by caller when needed.
        res = run_plan_privileged(plan)
        out = []
        out.append(f"Comando: {' '.join(['pkexec', '...'] ) if not is_root() else 'execução direta (root)'}")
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
