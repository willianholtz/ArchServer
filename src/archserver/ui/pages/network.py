from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from archserver.core.network import get_network_info
from archserver.core.privileged import run_plan_privileged
from archserver.core.system import is_root
from archserver.services.network import (
    NetworkPlanInput,
    build_network_plan,
    detect_dhcp_server_conflict,
    render_plan_preview,
    validate_network_plan,
)


class NetworkPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._info = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(14)

        title = QLabel("Rede")
        title.setObjectName("pageTitle")
        hint = QLabel("Diagnóstico e planejamento de rede (somente leitura). Aplicação só com confirmação + root e gerenciador identificado.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)

        # top
        top = QHBoxLayout()
        self.refresh_btn = QPushButton("Atualizar informações")
        self.refresh_btn.setObjectName("secondary")
        self.refresh_btn.clicked.connect(self.refresh_info)
        self.show_routes_btn = QPushButton("Ver rotas/DNS")
        self.show_routes_btn.setObjectName("secondary")
        self.show_routes_btn.clicked.connect(self.show_routes_dns)
        top.addWidget(self.refresh_btn)
        top.addWidget(self.show_routes_btn)
        top.addStretch(1)

        # info card
        info_card = QFrame(); info_card.setObjectName("card")
        il = QHBoxLayout(info_card)
        il.setContentsMargins(18, 18, 18, 18)
        il.setSpacing(14)

        left = QVBoxLayout()
        iface_title = QLabel("Interfaces")
        iface_title.setObjectName("cardTitle")
        left.addWidget(iface_title)
        self.iface_list = QListWidget()
        self.iface_list.currentRowChanged.connect(self.on_select_iface)
        left.addWidget(self.iface_list)

        right = QVBoxLayout()
        detail_title = QLabel("Detalhes")
        detail_title.setObjectName("cardTitle")
        self.detail = QTextBrowser()
        self.detail.setObjectName("output")
        self.detail.setMinimumHeight(180)
        right.addWidget(detail_title)
        right.addWidget(self.detail)
        il.addLayout(left, 1)
        il.addLayout(right, 2)

        # config card
        cfg_card = QFrame(); cfg_card.setObjectName("card")
        form = QFormLayout(cfg_card)
        form.setContentsMargins(18, 18, 18, 18)
        form.setSpacing(8)

        self.manager_label = QLabel("-")
        self.conn_label = QLabel("-")
        self.ipv4_mode = QComboBox(); self.ipv4_mode.addItems(["dhcp", "static", "manual"])
        self.ipv4_addr = QLineEdit(); self.ipv4_addr.setPlaceholderText("ex.: 192.168.1.50")
        self.ipv4_prefix = QLineEdit("24")
        self.ipv4_gw = QLineEdit(); self.ipv4_gw.setPlaceholderText("ex.: 192.168.1.1")
        self.ipv4_dns1 = QLineEdit(); self.ipv4_dns1.setPlaceholderText("DNS primário")
        self.ipv4_dns2 = QLineEdit(); self.ipv4_dns2.setPlaceholderText("DNS secundário")

        self.ipv6_mode = QComboBox(); self.ipv6_mode.addItems(["auto", "static", "ignore", "manual"])
        self.ipv6_addr = QLineEdit(); self.ipv6_addr.setPlaceholderText("ex.: 2001:db8::10")
        self.ipv6_prefix = QLineEdit("64")
        self.ipv6_gw = QLineEdit(); self.ipv6_gw.setPlaceholderText("gateway IPv6")
        self.ipv6_dns1 = QLineEdit(); self.ipv6_dns1.setPlaceholderText("DNS IPv6 primário")
        self.ipv6_dns2 = QLineEdit(); self.ipv6_dns2.setPlaceholderText("DNS IPv6 secundário")

        form.addRow("Gerenciador (detectado)", self.manager_label)
        form.addRow("Conexão/perfil", self.conn_label)
        form.addRow("IPv4 modo", self.ipv4_mode)
        form.addRow("IPv4 endereço", self.ipv4_addr)
        form.addRow("IPv4 prefixo", self.ipv4_prefix)
        form.addRow("IPv4 gateway", self.ipv4_gw)
        form.addRow("IPv4 DNS 1", self.ipv4_dns1)
        form.addRow("IPv4 DNS 2", self.ipv4_dns2)
        form.addRow("IPv6 modo", self.ipv6_mode)
        form.addRow("IPv6 endereço", self.ipv6_addr)
        form.addRow("IPv6 prefixo", self.ipv6_prefix)
        form.addRow("IPv6 gateway", self.ipv6_gw)
        form.addRow("IPv6 DNS 1", self.ipv6_dns1)
        form.addRow("IPv6 DNS 2", self.ipv6_dns2)

        actions = QHBoxLayout()
        self.validate_btn = QPushButton("Validar")
        self.validate_btn.setObjectName("secondary")
        self.validate_btn.clicked.connect(self.validate_form)
        self.preview_btn = QPushButton("Gerar prévia (não aplica)")
        self.preview_btn.clicked.connect(self.generate_preview)
        self.apply_btn = QPushButton("Aplicar rede (confirma + root)")
        self.apply_btn.clicked.connect(self.apply_plan)
        actions.addWidget(self.validate_btn)
        actions.addWidget(self.preview_btn)
        actions.addWidget(self.apply_btn)
        actions.addStretch(1)
        form.addRow("", actions)

        # output
        out_card = QFrame(); out_card.setObjectName("card")
        ol = QVBoxLayout(out_card)
        ol.setContentsMargins(18, 18, 18, 18)
        ol.setSpacing(8)
        out_title = QLabel("Prévia / Resultado")
        out_title.setObjectName("cardTitle")
        ol.addWidget(out_title)
        self.output = QTextBrowser()
        self.output.setObjectName("output")
        self.output.setMinimumHeight(160)
        self.output.setPlainText("Selecione uma interface e gere a prévia. Nada será aplicado automaticamente.")
        ol.addWidget(self.output)

        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addLayout(top)
        layout.addWidget(info_card)
        layout.addWidget(cfg_card)
        layout.addWidget(out_card, 1)

        self.refresh_info()

    def refresh_info(self) -> None:
        self._info = get_network_info()
        self.iface_list.clear()
        for iface in self._info.interfaces:
            self.iface_list.addItem(f"{iface.name}  [{iface.state or '?'}]  {iface.iface_type}")
        if self._info.interfaces:
            self.iface_list.setCurrentRow(0)
        else:
            self.detail.setPlainText("Nenhuma interface encontrada.")
        self.output.setPlainText("Informações atualizadas. Nenhuma alteração aplicada.")

    def _selected_iface(self):
        if not self._info:
            return None
        idx = self.iface_list.currentRow()
        if 0 <= idx < len(self._info.interfaces):
            return self._info.interfaces[idx]
        return None

    def on_select_iface(self, row: int) -> None:
        iface = self._selected_iface()
        if not iface:
            return
        lines = [
            f"Nome: {iface.name}",
            f"Tipo: {iface.iface_type or '?'}",
            f"Estado: {iface.state or '?'}",
            f"MAC: {iface.mac or '?'}",
            f"MTU: {iface.mtu or '?'}",
            f"Gerenciador: {iface.manager}",
            f"Conexão: {iface.connection or '(n/d)'}",
            f"Endereçamento (heurística): {iface.dhcp_hint}",
            "",
            "IPv4:",
        ]
        lines += [f"- {a}" for a in (iface.ipv4 or ["(nenhum)"])]
        lines += ["", "IPv6:"]
        lines += [f"- {a}" for a in (iface.ipv6 or ["(nenhum)"])]
        conflict = detect_dhcp_server_conflict(iface.name)
        if conflict:
            lines += ["", f"ALERTA: {conflict}"]
        self.detail.setPlainText("\n".join(lines))
        self.manager_label.setText(iface.manager)
        self.conn_label.setText(iface.connection or "(não identificada)")

        # prefill sensible defaults
        if iface.ipv4:
            ip = iface.ipv4[0].split("/")[0]
            prefix = iface.ipv4[0].split("/")[1] if "/" in iface.ipv4[0] else "24"
            self.ipv4_addr.setText(ip)
            self.ipv4_prefix.setText(prefix)
        if iface.ipv6:
            ip6 = next((a for a in iface.ipv6 if not a.startswith("fe80:")), iface.ipv6[0])
            self.ipv6_addr.setText(ip6.split("/")[0])
            self.ipv6_prefix.setText(ip6.split("/")[1] if "/" in ip6 else "64")
        if iface.dhcp_hint == "dhcp":
            self.ipv4_mode.setCurrentText("dhcp")
        elif iface.dhcp_hint == "static":
            self.ipv4_mode.setCurrentText("static")

    def show_routes_dns(self) -> None:
        if not self._info:
            self.refresh_info()
        info = self._info
        lines = [
            f"Gerenciador de rede: {info.network_manager}",
            f"Gateway padrão: {info.gateway or '(não detectado)'}",
            f"Rota padrão: {info.default_route or '(não detectada)'}",
            "",
            "DNS:",
        ]
        lines += [f"- {d}" for d in (info.dns_servers or ["(nenhum)"])]
        lines += ["", "Rotas:"]
        lines += [f"- {r}" for r in (info.routes or ["(nenhuma)"])]
        if info.notes:
            lines += ["", "Observações:"] + [f"- {n}" for n in info.notes]
        self.output.setPlainText("\n".join(lines))

    def _build_input(self) -> NetworkPlanInput | None:
        iface = self._selected_iface()
        if not iface:
            return None
        return NetworkPlanInput(
            interface=iface.name,
            manager=iface.manager,
            connection=iface.connection,
            ipv4_mode=self.ipv4_mode.currentText(),
            ipv4_address=self.ipv4_addr.text().strip(),
            ipv4_prefix=self.ipv4_prefix.text().strip(),
            ipv4_gateway=self.ipv4_gw.text().strip(),
            ipv4_dns1=self.ipv4_dns1.text().strip(),
            ipv4_dns2=self.ipv4_dns2.text().strip(),
            ipv6_mode=self.ipv6_mode.currentText(),
            ipv6_address=self.ipv6_addr.text().strip(),
            ipv6_prefix=self.ipv6_prefix.text().strip(),
            ipv6_gateway=self.ipv6_gw.text().strip(),
            ipv6_dns1=self.ipv6_dns1.text().strip(),
            ipv6_dns2=self.ipv6_dns2.text().strip(),
        )

    def validate_form(self) -> bool:
        data = self._build_input()
        if not data:
            QMessageBox.warning(self, "Rede", "Selecione uma interface.")
            return False
        res = validate_network_plan(data)
        lines = []
        if res.errors:
            lines.append("ERROS:")
            lines.extend(f"- {e}" for e in res.errors)
        if res.warnings:
            lines.append("AVISOS:")
            lines.extend(f"- {w}" for w in res.warnings)
        if not lines:
            lines.append("Validação OK.")
        self.output.setPlainText("\n".join(lines))
        return res.ok

    def generate_preview(self) -> None:
        data = self._build_input()
        if not data:
            QMessageBox.warning(self, "Rede", "Selecione uma interface.")
            return
        res = validate_network_plan(data)
        preview = render_plan_preview(data)
        plan = build_network_plan(data)
        parts = [preview, ""]
        if res.errors:
            parts.append("ERROS:")
            parts.extend(f"- {e}" for e in res.errors)
            parts.append("")
        if res.warnings:
            parts.append("AVISOS:")
            parts.extend(f"- {w}" for w in res.warnings)
            parts.append("")
        parts.append("Comandos planejados (somente após confirmação + root):")
        if plan.commands:
            parts.extend(f"- {' '.join(c)}" for c in plan.commands)
        else:
            parts.append("- (nenhum: gerenciador não suportado/identificado para aplicação automática segura)")
        self.output.setPlainText("\n".join(parts))

    def apply_plan(self) -> None:
        data = self._build_input()
        if not data:
            QMessageBox.warning(self, "Rede", "Selecione uma interface.")
            return
        res = validate_network_plan(data)
        if not res.ok:
            self.validate_form()
            QMessageBox.warning(self, "Validação", "Corrija os erros antes de aplicar.")
            return
        if data.manager != "NetworkManager":
            QMessageBox.warning(self, "Gerenciador não suportado", "Aplicação automática segura suportada apenas para conexões gerenciadas pelo NetworkManager identificadas. Nenhuma alteração foi feita.")
            return
        plan = build_network_plan(data)
        if not plan.commands:
            QMessageBox.warning(self, "Sem plano", "Nenhum comando gerado para este gerenciador.")
            return

        preview = render_plan_preview(data)
        warn = "\n".join(res.warnings[:8])
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Warning)
        msg.setWindowTitle("Confirmar alteração de rede")
        msg.setText("Aplicar configuração de rede agora?")
        msg.setInformativeText(
            f"Interface: {data.interface}\nGerenciador: {data.manager}\nConexão: {data.connection}\n\n"
            "ATENÇÃO: isso pode derrubar a conectividade (inclusive SSH/admin). Tenha acesso local/console.\n"
            "Nada será feito sem confirmação e senha de administrador.\n\n"
            f"Avisos:\n{warn}"
        )
        msg.setDetailedText(preview + "\n\nComandos:\n" + "\n".join(" ".join(c) for c in plan.commands))
        msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        msg.setDefaultButton(QMessageBox.StandardButton.No)
        if msg.exec() != QMessageBox.StandardButton.Yes:
            return

        proc = run_plan_privileged(plan)
        out = [f"Código de saída: {proc.returncode}", ""]
        if proc.stdout.strip():
            out += ["SAÍDA:", proc.stdout.rstrip(), ""]
        if proc.stderr.strip():
            out += ["ERROS:", proc.stderr.rstrip(), ""]
        if proc.returncode == 0:
            out.append("Comandos executados. Verifique conectividade e a configuração na tela.")
        else:
            out.append("Falha. Nenhum rollback automático completo foi garantido para rede; verifique conectividade/configuração manualmente se necessário.")
        self.output.setPlainText("\n".join(out))
        self.refresh_info()
