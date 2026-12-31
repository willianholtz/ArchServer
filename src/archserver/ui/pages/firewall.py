from __future__ import annotations

import os
import tempfile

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

from archserver.core.dependencies import build_install_plan, check_dependencies, missing_packages
from archserver.core.privileged import run_plan_privileged
from archserver.core.system import is_root, run, which
from archserver.ui import theme
from archserver.services.firewall import (
    DEPENDENCIES,
    NFT_CONF,
    NFT_SERVICE,
    FirewallRule,
    build_apply_preview,
    build_firewall_plan,
    generate_nft_config,
    get_firewall_status,
    list_loaded_ruleset,
    list_tables,
    parse_managed_rules,
    profile_basic,
    profile_dhcp,
    profile_samba,
    validate_plan,
)


class FirewallPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._rules: list[FirewallRule] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(14)

        title = QLabel("Firewall (nftables)")
        title.setObjectName("pageTitle")
        hint = QLabel(
            "Gerencia apenas o bloco/tabela do ArchServer (inet archserver). Não usa flush ruleset e não assume regras externas. "
            "Nada é aplicado sem confirmação e privilégios."
        )
        hint.setObjectName("muted")
        hint.setWordWrap(True)

        # Status
        status_card = QFrame(); status_card.setObjectName("card")
        sl = QVBoxLayout(status_card)
        sl.setContentsMargins(18, 18, 18, 18)
        sl.setSpacing(6)
        st = QLabel("Status")
        st.setObjectName("cardTitle")
        self.dep_label = QLabel("Dependência: verificando...")
        self.svc_label = QLabel("Serviço: verificando...")
        self.cfg_label = QLabel("Configuração: verificando...")
        self.rules_label = QLabel("Ruleset carregado: verificando...")
        self.conflict_label = QLabel("Conflitos: verificando...")
        for w in [self.dep_label, self.svc_label, self.cfg_label, self.rules_label, self.conflict_label]:
            w.setObjectName("muted")
            w.setWordWrap(True)
        sbtns = QHBoxLayout()
        self.refresh_status_btn = QPushButton("Atualizar status")
        self.refresh_status_btn.setObjectName("secondary")
        self.refresh_status_btn.clicked.connect(self.refresh_status)
        self.install_dep_btn = QPushButton("Instalar dependência (pacman)")
        self.install_dep_btn.setObjectName("secondary")
        self.install_dep_btn.clicked.connect(self.offer_install_dependency)
        self.show_ruleset_btn = QPushButton("Ver ruleset atual")
        self.show_ruleset_btn.setObjectName("secondary")
        self.show_ruleset_btn.clicked.connect(self.show_ruleset)
        self.load_managed_btn = QPushButton("Carregar regras gerenciadas")
        self.load_managed_btn.setObjectName("secondary")
        self.load_managed_btn.clicked.connect(self.load_managed)
        sbtns.addWidget(self.refresh_status_btn)
        sbtns.addWidget(self.install_dep_btn)
        sbtns.addWidget(self.show_ruleset_btn)
        sbtns.addWidget(self.load_managed_btn)
        sbtns.addStretch(1)
        sl.addWidget(st)
        sl.addWidget(self.dep_label)
        sl.addWidget(self.svc_label)
        sl.addWidget(self.cfg_label)
        sl.addWidget(self.rules_label)
        sl.addWidget(self.conflict_label)
        sl.addLayout(sbtns)

        # Rules editor
        rules_card = QFrame(); rules_card.setObjectName("card")
        rl = QHBoxLayout(rules_card)
        rl.setContentsMargins(18, 18, 18, 18)
        rl.setSpacing(14)

        left = QVBoxLayout()
        lt = QLabel("Regras gerenciadas (ArchServer)")
        lt.setObjectName("cardTitle")
        self.rule_list = QListWidget()
        self.rule_list.currentRowChanged.connect(self.on_select_rule)
        lbtns = QHBoxLayout()
        self.add_btn = QPushButton("Nova")
        self.add_btn.setObjectName("secondary")
        self.add_btn.clicked.connect(self.add_rule)
        self.remove_btn = QPushButton("Remover")
        self.remove_btn.setObjectName("secondary")
        self.remove_btn.clicked.connect(self.remove_rule)
        lbtns.addWidget(self.add_btn)
        lbtns.addWidget(self.remove_btn)
        left.addWidget(lt)
        left.addWidget(self.rule_list, 1)
        left.addLayout(lbtns)

        form = QFormLayout()
        form.setSpacing(8)
        self.r_name = QLineEdit(); self.r_name.setPlaceholderText("nome/descrição curta")
        self.r_enabled = QCheckBox("Regra habilitada")
        self.r_enabled.setChecked(True)
        self.r_chain = QComboBox(); self.r_chain.addItems(["input", "output", "forward"])
        self.r_action = QComboBox(); self.r_action.addItems(["accept", "drop", "reject"])
        self.r_proto = QComboBox(); self.r_proto.addItems(["tcp", "udp", "icmp", "any"])
        self.r_port = QLineEdit(); self.r_port.setPlaceholderText("ex.: 22 ou 67-68 (TCP/UDP)")
        self.r_source = QLineEdit(); self.r_source.setPlaceholderText("ex.: 192.168.1.0/24 ou 2001:db8::/64")
        self.r_dest = QLineEdit(); self.r_dest.setPlaceholderText("opcional")
        self.r_ifin = QLineEdit(); self.r_ifin.setPlaceholderText("ex.: enp1s0 (opcional)")
        self.r_ifout = QLineEdit(); self.r_ifout.setPlaceholderText("opcional")
        self.r_family = QComboBox(); self.r_family.addItems(["any", "ipv4", "ipv6"])
        self.r_comment = QLineEdit(); self.r_comment.setPlaceholderText("comentário (opcional)")
        self.save_rule_btn = QPushButton("Salvar regra na lista")
        self.save_rule_btn.setObjectName("secondary")
        self.save_rule_btn.clicked.connect(self.apply_form_to_rule)

        form.addRow("Nome", self.r_name)
        form.addRow("", self.r_enabled)
        form.addRow("Chain", self.r_chain)
        form.addRow("Ação", self.r_action)
        form.addRow("Protocolo", self.r_proto)
        form.addRow("Porta(s)", self.r_port)
        form.addRow("Origem (IP/CIDR)", self.r_source)
        form.addRow("Destino (IP/CIDR)", self.r_dest)
        form.addRow("Interface entrada", self.r_ifin)
        form.addRow("Interface saída", self.r_ifout)
        form.addRow("Família", self.r_family)
        form.addRow("Comentário", self.r_comment)
        form.addRow("", self.save_rule_btn)

        right_wrap = QWidget(); right_wrap.setLayout(form)
        rl.addLayout(left, 1)
        rl.addWidget(right_wrap, 2)

        # Profiles + actions
        action_card = QFrame(); action_card.setObjectName("card")
        al = QVBoxLayout(action_card)
        al.setContentsMargins(18, 18, 18, 18)
        al.setSpacing(8)
        at = QLabel("Perfis / Prévia / Aplicação")
        at.setObjectName("cardTitle")
        prow = QHBoxLayout()
        self.profile = QComboBox()
        self.profile.addItems(["Servidor básico", "Servidor DHCP", "Servidor Samba", "Personalizado (não altera)"])
        self.apply_profile_btn = QPushButton("Carregar perfil (prévia)")
        self.apply_profile_btn.setObjectName("secondary")
        self.apply_profile_btn.clicked.connect(self.load_profile)
        prow.addWidget(QLabel("Perfil:"))
        prow.addWidget(self.profile, 1)
        prow.addWidget(self.apply_profile_btn)
        prow.addStretch(1)

        arow = QHBoxLayout()
        self.validate_btn = QPushButton("Validar")
        self.validate_btn.setObjectName("secondary")
        self.validate_btn.clicked.connect(self.validate_rules)
        self.preview_btn = QPushButton("Gerar prévia (não aplica)")
        self.preview_btn.clicked.connect(self.generate_preview)
        self.nft_check_btn = QPushButton("Validar com nft -c")
        self.nft_check_btn.setObjectName("secondary")
        self.nft_check_btn.clicked.connect(self.run_nft_check)
        self.apply_btn = QPushButton("Aplicar firewall (confirma + root)")
        self.apply_btn.clicked.connect(self.apply_plan)
        arow.addWidget(self.validate_btn)
        arow.addWidget(self.preview_btn)
        arow.addWidget(self.nft_check_btn)
        arow.addWidget(self.apply_btn)
        arow.addStretch(1)

        self.output = QTextBrowser()
        self.output.setObjectName("output")
        self.output.setMinimumHeight(220)
        self.output.setPlainText("Gere uma prévia para ver o config nftables gerado. Nada é aplicado automaticamente.")

        al.addWidget(at)
        al.addLayout(prow)
        al.addLayout(arow)
        al.addWidget(self.output)

        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addWidget(status_card)
        layout.addWidget(rules_card)
        layout.addWidget(action_card, 1)

        self.refresh_status()
        self.load_managed(silent=True)

    def _refresh_list(self) -> None:
        self.rule_list.clear()
        for r in self._rules:
            en = "on" if r.enabled else "off"
            label = f"[{en}] {r.chain} {r.action} {r.proto} {r.port or '*'} {r.source or ''} ({r.name or r.comment or 'sem nome'})"
            QListWidgetItem(label, self.rule_list)

    def on_select_rule(self, row: int) -> None:
        if 0 <= row < len(self._rules):
            r = self._rules[row]
            self.r_name.setText(r.name)
            self.r_enabled.setChecked(r.enabled)
            self.r_chain.setCurrentText(r.chain)
            self.r_action.setCurrentText(r.action)
            self.r_proto.setCurrentText(r.proto)
            self.r_port.setText(r.port)
            self.r_source.setText(r.source)
            self.r_dest.setText(r.destination)
            self.r_ifin.setText(r.iface_in)
            self.r_ifout.setText(r.iface_out)
            self.r_family.setCurrentText(r.family)
            self.r_comment.setText(r.comment)

    def add_rule(self) -> None:
        self._rules.append(FirewallRule(name="Nova regra", chain="input", action="accept", proto="tcp", port="22", comment="archserver"))
        self._refresh_list()
        self.rule_list.setCurrentRow(len(self._rules) - 1)

    def remove_rule(self) -> None:
        idx = self.rule_list.currentRow()
        if idx < 0 or idx >= len(self._rules):
            return
        if QMessageBox.question(self, "Remover regra", "Remover a regra selecionada da lista gerenciada?") != QMessageBox.StandardButton.Yes:
            return
        self._rules.pop(idx)
        self._refresh_list()

    def apply_form_to_rule(self) -> None:
        idx = self.rule_list.currentRow()
        if idx < 0 or idx >= len(self._rules):
            QMessageBox.warning(self, "Regra", "Selecione/crie uma regra primeiro.")
            return
        self._rules[idx] = FirewallRule(
            name=self.r_name.text().strip(),
            enabled=self.r_enabled.isChecked(),
            chain=self.r_chain.currentText(),
            action=self.r_action.currentText(),
            proto=self.r_proto.currentText(),
            port=self.r_port.text().strip(),
            source=self.r_source.text().strip(),
            destination=self.r_dest.text().strip(),
            iface_in=self.r_ifin.text().strip(),
            iface_out=self.r_ifout.text().strip(),
            family=self.r_family.currentText(),
            comment=self.r_comment.text().strip(),
        )
        self._refresh_list()
        self.rule_list.setCurrentRow(idx)
        self.output.setPlainText("Regra salva na lista (não aplicada). Gere a prévia para revisar.")

    def load_profile(self) -> None:
        name = self.profile.currentText()
        if name.startswith("Personalizado"):
            QMessageBox.information(self, "Perfil", "Perfil personalizado: nenhuma alteração feita.")
            return
        mapping = {
            "Servidor básico": profile_basic,
            "Servidor DHCP": profile_dhcp,
            "Servidor Samba": profile_samba,
        }
        rules = mapping[name]()
        # append rather than overwrite? safer: ask
        if self._rules:
            if QMessageBox.question(self, "Carregar perfil", "Substituir a lista atual de regras gerenciadas pelo perfil selecionado? (Escolha Não para adicionar ao final)") == QMessageBox.StandardButton.Yes:
                self._rules = rules
            else:
                self._rules.extend(rules)
        else:
            self._rules = rules
        self._refresh_list()
        self.generate_preview()
        self.output.setPlainText(
            "Perfil carregado na lista (NÃO aplicado).\n\nAVISO: revise as regras. Não bloqueie SSH/acesso administrativo sem confirmar.\n\n" + self.output.toPlainText()
        )

    def refresh_status(self) -> None:
        statuses = check_dependencies(DEPENDENCIES)
        missing = missing_packages(statuses)
        if missing:
            self.dep_label.setText(f"Dependência: FALTANDO ({', '.join(missing)})")
            self.dep_label.setStyleSheet(theme.status("warn"))
        else:
            self.dep_label.setText("Dependência: nftables presente")
            self.dep_label.setStyleSheet(theme.status("ok"))
        st = get_firewall_status()
        svc = st.get("service", "desconhecido")
        self.svc_label.setText(f"Serviço ({NFT_SERVICE}): {svc}")
        self.svc_label.setStyleSheet(theme.status("ok") if svc == "active" else theme.status("neutral"))
        self.cfg_label.setText(f"Configuração ({NFT_CONF}): {st.get('config')} | Tabelas: {', '.join(list_tables()) or '(nenhuma)'}")
        self.rules_label.setText(f"Ruleset carregado: {st.get('rules')}")
        self.conflict_label.setText(f"Conflitos/ferramentas: {st.get('conflicts')}")

    def show_ruleset(self) -> None:
        text = list_loaded_ruleset()
        self.output.setPlainText("RULESET ATUAL (somente leitura)\n$ nft list ruleset\n\n" + text)

    def load_managed(self, silent: bool = False) -> None:
        rules = parse_managed_rules()
        if rules:
            self._rules = rules
            self._refresh_list()
            if not silent:
                self.output.setPlainText(f"Carregadas {len(rules)} regra(s) do bloco gerenciado do ArchServer.")
        elif not silent:
            self.output.setPlainText("Nenhum bloco gerenciado do ArchServer encontrado em /etc/nftables.conf.")

    def validate_rules(self) -> bool:
        res = validate_plan(self._rules)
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
        res = validate_plan(self._rules)
        if not res.ok:
            self.validate_rules()
            return
        content = generate_nft_config(self._rules)
        plan = build_firewall_plan(self._rules)
        parts = [
            "PRÉVIA (nenhuma alteração aplicada)",
            f"Arquivo: {NFT_CONF}",
            f"Serviço: {NFT_SERVICE}",
            f"Regras gerenciadas: {len([r for r in self._rules if r.enabled])} ativas / {len(self._rules)} total",
            "",
            "Comandos (somente após confirmação + root):",
            *[f"- {' '.join(c)}" for c in plan.commands],
        ]
        if res.warnings:
            parts += ["", "AVISOS:"] + [f"- {w}" for w in res.warnings]
        parts += ["", "Conteúdo gerado (bloco gerenciado preserva o restante):", "----------------------------------------", content.rstrip(), "----------------------------------------"]
        self.output.setPlainText("\n".join(parts))

    def run_nft_check(self) -> None:
        res = validate_plan(self._rules)
        if not res.ok:
            self.validate_rules()
            return
        if not which("nft"):
            self.output.setPlainText("nft não encontrado. Instale nftables para validar.")
            return
        content = generate_nft_config(self._rules)
        tmp = os.path.join(tempfile.gettempdir(), "archserver-nftables-preview.conf")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(content)
        proc = run(["nft", "-c", "-f", tmp])
        lines = [f"$ nft -c -f {tmp}", "", (proc.stdout or proc.stderr or "(sem saída)").strip()]
        lines.insert(0, "nft -c: OK" if proc.ok else "nft -c: ERRO")
        if res.warnings:
            lines += ["", "AVISOS:"] + [f"- {w}" for w in res.warnings]
        self.output.setPlainText("\n".join(lines))

    def offer_install_dependency(self) -> None:
        statuses = check_dependencies(DEPENDENCIES)
        missing = missing_packages(statuses)
        if not missing:
            QMessageBox.information(self, "Dependências", "nftables já está instalado.")
            self.refresh_status()
            return
        plan = build_install_plan(missing)
        msg = (
            "Pacotes necessários para o módulo Firewall:\n\n"
            + "\n".join([f"- {s.dependency.package}: {s.dependency.reason}" for s in statuses if not s.installed])
            + "\n\nSerá executado (somente se você confirmar):\n"
            + " ".join(plan.command)
            + "\n\nNenhum pacote será instalado automaticamente. Deseja continuar?"
        )
        if QMessageBox.question(self, "Instalar dependências", msg) != QMessageBox.StandardButton.Yes:
            return
        from archserver.core.models import ActionPlan
        install_action = ActionPlan(
            title="Instalar dependências Firewall",
            description="Instala nftables (pacman).",
            commands=[plan.command],
            writes=[],
            requires_root=True,
            risk="medium",
            restore_on_failure=False,
        )
        self._run_action(install_action, success_msg="Instalação concluída (veja o resultado).", refresh=True)

    def apply_plan(self) -> None:
        res = validate_plan(self._rules)
        if not res.ok:
            self.validate_rules()
            QMessageBox.warning(self, "Validação", "Corrija os erros antes de aplicar.")
            return
        statuses = check_dependencies(DEPENDENCIES)
        missing = missing_packages(statuses)
        if missing:
            QMessageBox.warning(self, "Dependência ausente", f"Instale primeiro: {', '.join(missing)}")
            return
        if not which("nft"):
            QMessageBox.warning(self, "nft ausente", "Comando nft não encontrado.")
            return

        # pre-check with nft -c on temp file
        content = generate_nft_config(self._rules)
        tmp = os.path.join(tempfile.gettempdir(), "archserver-nftables-preview.conf")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(content)
        check = run(["nft", "-c", "-f", tmp])
        if not check.ok:
            self.output.setPlainText("nft -c reprovou a configuração. Corrija antes de aplicar.\n\n" + (check.stdout or check.stderr))
            QMessageBox.warning(self, "nft -c", "A configuração não passou na validação nft -c. Veja a saída.")
            return

        if res.warnings:
            warn_text = "\n".join(f"- {w}" for w in res.warnings[:10])
            if QMessageBox.warning(self, "Avisos de segurança", f"Há avisos:\n\n{warn_text}\n\nDeseja continuar mesmo assim?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return

        plan = build_firewall_plan(self._rules)
        preview = build_apply_preview(self._rules)
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Question)
        msg.setWindowTitle("Confirmar aplicação do Firewall")
        msg.setText("Aplicar a configuração de firewall agora?")
        msg.setInformativeText(
            f"Arquivo: {NFT_CONF}\nServiço: {NFT_SERVICE}\n\n"
            "Será feito backup, gravado o bloco gerenciado (sem flush ruleset), validado com nft -c e o serviço será habilitado/reiniciado.\n"
            "Nada será feito sem sua confirmação e senha de administrador."
        )
        msg.setDetailedText(preview)
        msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        msg.setDefaultButton(QMessageBox.StandardButton.No)
        if msg.exec() != QMessageBox.StandardButton.Yes:
            return
        self._run_action(plan, success_msg="Firewall aplicado. Verifique o status/resultado abaixo.", refresh=True)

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
