from __future__ import annotations

import threading
import urllib.parse

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from archserver.core.dependencies import build_install_plan, check_dependencies, missing_packages
from archserver.core.models import ActionPlan
from archserver.core.privileged import run_plan_privileged
from archserver.core.system import is_root
from archserver.services import adblock
from archserver.ui import theme


class _DownloadWorker(QObject):
    finished = Signal(object)

    def __init__(self, config: adblock.AdblockConfig) -> None:
        super().__init__()
        self._config = config

    def run(self) -> None:
        try:
            results = adblock.download_sources(self._config)
        except Exception as e:
            results = [{"name": "(geral)", "url": "", "ok": False, "count": 0, "error": str(e)}]
        self.finished.emit(results)


class AdblockPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._last_plan: ActionPlan | None = None
        self._dl_thread: threading.Thread | None = None
        self._dl_worker: _DownloadWorker | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(14)

        title = QLabel("Adblock (DNS)")
        title.setObjectName("pageTitle")
        hint = QLabel(
            "Bloqueie anúncios e rastreadores para toda a rede usando o dnsmasq. "
            "As listas são baixadas apenas para o seu usuário; nada muda no sistema "
            "sem confirmação e privilégio."
        )
        hint.setObjectName("muted")
        hint.setWordWrap(True)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        container = QWidget()
        cl = QVBoxLayout(container)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(12)
        scroll.setWidget(container)

        # ---- Status ----
        status_card, sl = self._card("Status")
        self.dep_label = QLabel("Dependência: verificando...")
        self.svc_label = QLabel("Serviço: verificando...")
        self.conf_label = QLabel("Configuração: verificando...")
        self.confdir_label = QLabel("conf-dir: verificando...")
        self.dns_label = QLabel("DNS dos clientes: verificando...")
        for w in [self.dep_label, self.svc_label, self.conf_label, self.confdir_label, self.dns_label]:
            w.setObjectName("muted")
            w.setWordWrap(True)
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
        for w in [self.dep_label, self.svc_label, self.conf_label, self.confdir_label, self.dns_label]:
            sl.addWidget(w)
        sl.addLayout(btns)

        # ---- Fontes ----
        sources_card, sl2 = self._card("Listas de bloqueio (fontes)")
        self.sources_list = QListWidget()
        self.sources_list.setMinimumHeight(84)
        sl2.addWidget(self.sources_list)
        src_row = QHBoxLayout()
        self.src_url = QLineEdit()
        self.src_url.setPlaceholderText("https://exemplo.com/lista.txt (apenas http/https)")
        add_btn = QPushButton("Adicionar")
        add_btn.setObjectName("secondary")
        add_btn.clicked.connect(self._add_source)
        rm_btn = QPushButton("Remover selecionada")
        rm_btn.setObjectName("secondary")
        rm_btn.clicked.connect(self._remove_source)
        src_row.addWidget(self.src_url, 1)
        src_row.addWidget(add_btn)
        src_row.addWidget(rm_btn)
        sl2.addLayout(src_row)
        dl_row = QHBoxLayout()
        self.dl_btn = QPushButton("Baixar/atualizar listas")
        self.dl_btn.clicked.connect(self._start_download)
        self.dl_status = QLabel("Listas: nunca baixadas")
        self.dl_status.setObjectName("muted")
        self.dl_status.setWordWrap(True)
        dl_row.addWidget(self.dl_btn)
        dl_row.addWidget(self.dl_status, 1)
        sl2.addLayout(dl_row)

        # ---- Whitelist ----
        wl_card, sl3 = self._card("Ignorar (whitelist) — um domínio por linha, nunca será bloqueado")
        self.whitelist_edit = QPlainTextEdit()
        self.whitelist_edit.setPlaceholderText("ex.: portal.exemplo.com.br")
        self.whitelist_edit.setMinimumHeight(76)
        sl3.addWidget(self.whitelist_edit)
        wl_row = QHBoxLayout()
        save_wl_btn = QPushButton("Salvar whitelist")
        save_wl_btn.setObjectName("secondary")
        save_wl_btn.clicked.connect(self._save_whitelist)
        self.wl_status = QLabel("")
        self.wl_status.setObjectName("muted")
        self.wl_status.setWordWrap(True)
        wl_row.addWidget(save_wl_btn)
        wl_row.addWidget(self.wl_status, 1)
        sl3.addLayout(wl_row)

        # ---- Ações ----
        actions_card, sl4 = self._card("Aplicar")
        actions = QHBoxLayout()
        self.validate_btn = QPushButton("Validar")
        self.validate_btn.setObjectName("secondary")
        self.validate_btn.clicked.connect(self.validate_form)
        self.preview_btn = QPushButton("Gerar prévia (não aplica)")
        self.preview_btn.clicked.connect(self.generate_preview)
        self.apply_btn = QPushButton("Ativar adblock (confirma + root)")
        self.apply_btn.clicked.connect(self.apply_plan)
        self.disable_btn = QPushButton("Desativar")
        self.disable_btn.setObjectName("secondary")
        self.disable_btn.clicked.connect(self.disable_adblock)
        actions.addWidget(self.validate_btn)
        actions.addWidget(self.preview_btn)
        actions.addWidget(self.apply_btn)
        actions.addWidget(self.disable_btn)
        actions.addStretch(1)
        sl4.addLayout(actions)
        note = QLabel("Nada é aplicado sem sua confirmação e senha de administrador.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        sl4.addWidget(note)

        # ---- Saída ----
        out_card, ol = self._card("Prévia / Resultado")
        self.output = QTextBrowser()
        self.output.setObjectName("output")
        self.output.setMinimumHeight(240)
        self.output.setPlainText(
            "Baixe as listas, gere a prévia para conferir os domínios e só então ative. "
            "Nada será aplicado automaticamente."
        )
        ol.addWidget(self.output)

        for w in [status_card, sources_card, wl_card, actions_card, out_card]:
            cl.addWidget(w)
        cl.addStretch(1)

        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addWidget(scroll, 1)

        config = adblock.load_config()
        self.whitelist_edit.setPlainText("\n".join(config.whitelist))
        self._refresh_sources_list()
        self.refresh_status()

    # ------------------------------------------------------------------ UI

    def _card(self, title: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("card")
        l = QVBoxLayout(card)
        l.setContentsMargins(18, 18, 18, 18)
        l.setSpacing(10)
        t = QLabel(title)
        t.setObjectName("cardTitle")
        l.addWidget(t)
        return card, l

    def _refresh_sources_list(self) -> None:
        config = adblock.load_config()
        counts = adblock.cached_counts(config)
        self.sources_list.clear()
        for src in config.sources:
            n = counts.get(src["url"], 0)
            suffix = f"{n} domínios" if n else "não baixada"
            item = QListWidgetItem(f"{src['name']} — {suffix}")
            item.setToolTip(src["url"])
            self.sources_list.addItem(item)
        self.dl_status.setText(f"Última atualização das listas: {adblock.last_update()}")

    def _add_source(self) -> None:
        url = adblock.normalize_url(self.src_url.text())
        if not url:
            QMessageBox.warning(
                self, "Fonte inválida",
                "Informe uma URL válida começando com http:// ou https:// (sem espaços).",
            )
            return
        config = adblock.load_config()
        if any(s["url"] == url for s in config.sources):
            QMessageBox.information(self, "Fonte já adicionada", "Esta URL já está na lista de fontes.")
            return
        if len(config.sources) >= adblock.MAX_SOURCES:
            QMessageBox.warning(self, "Limite de fontes", f"Máximo de {adblock.MAX_SOURCES} fontes.")
            return
        name = urllib.parse.urlparse(url).netloc
        config.sources.append({"name": name, "url": url})
        adblock.save_config(config)
        self.src_url.clear()
        self._refresh_sources_list()

    def _remove_source(self) -> None:
        row = self.sources_list.currentRow()
        if row < 0:
            QMessageBox.information(self, "Remover fonte", "Selecione uma fonte na lista primeiro.")
            return
        config = adblock.load_config()
        if not (0 <= row < len(config.sources)):
            return
        removed = config.sources.pop(row)
        adblock.save_config(config)
        self._refresh_sources_list()
        self.wl_status.setText(f"Fonte removida: {removed['name']} (cache local mantido até a próxima atualização).")

    def _save_whitelist(self) -> None:
        raw_lines = [l for l in self.whitelist_edit.toPlainText().splitlines() if l.strip()]
        invalid = [l.strip() for l in raw_lines if adblock.normalize_domain(l) is None]
        if invalid:
            QMessageBox.warning(
                self, "Whitelist inválida",
                "Estes itens não são domínios válidos:\n\n" + "\n".join(invalid[:20]),
            )
            return
        config = adblock.load_config()
        config.whitelist = [adblock.normalize_domain(l) for l in raw_lines if adblock.normalize_domain(l)]
        adblock.save_config(config)
        self.wl_status.setText(f"Whitelist salva ({len(config.whitelist)} domínios).")
        self.wl_status.setStyleSheet(theme.status("ok"))

    def _start_download(self) -> None:
        if self._dl_thread is not None and self._dl_thread.is_alive():
            return
        config = adblock.load_config()
        if not config.sources:
            QMessageBox.information(self, "Sem fontes", "Adicione ao menos uma fonte de lista.")
            return
        self.dl_btn.setEnabled(False)
        self.dl_btn.setText("Baixando listas...")
        self.dl_status.setText("Baixando... pode levar alguns segundos, dependendo da rede.")

        worker = _DownloadWorker(config)
        worker.finished.connect(self._on_download_done)

        def task() -> None:
            worker.run()

        self._dl_worker = worker
        self._dl_thread = threading.Thread(target=task, daemon=True)
        self._dl_thread.start()

    def _on_download_done(self, results: object) -> None:
        self._dl_thread = None
        self._dl_worker = None
        self.dl_btn.setEnabled(True)
        self.dl_btn.setText("Baixar/atualizar listas")
        rows = results if isinstance(results, list) else []
        lines = [f"Última atualização: {adblock.last_update()}"]
        for r in rows:
            name = r.get("name", "?")
            if r.get("ok"):
                lines.append(f"✓ {name}: {r.get('count', 0)} domínios")
            else:
                lines.append(f"✗ {name}: falhou — {r.get('error', 'erro desconhecido')}")
        self.dl_status.setText("\n".join(lines))
        self._refresh_sources_list()
        self.refresh_status()

    # ------------------------------------------------------------- Status

    def refresh_status(self) -> None:
        statuses = check_dependencies(adblock.DEPENDENCIES)
        missing = missing_packages(statuses)
        if missing:
            self.dep_label.setText(f"Dependência: FALTANDO ({', '.join(missing)})")
            self.dep_label.setStyleSheet(theme.status("warn"))
        else:
            self.dep_label.setText("Dependência: dnsmasq presente")
            self.dep_label.setStyleSheet(theme.status("ok"))

        st = adblock.get_adblock_status()
        svc = st.get("service", "desconhecido")
        self.svc_label.setText(f"Serviço (dnsmasq.service): {svc}")
        self.svc_label.setStyleSheet(theme.status("ok") if svc == "active" else theme.status("neutral"))

        conf = st.get("conf", "ausente")
        if conf == "ativo":
            self.conf_label.setText(f"Configuração: ATIVA — {st.get('domains', 0)} domínios bloqueados")
            self.conf_label.setStyleSheet(theme.status("ok"))
        elif conf == "desativado":
            self.conf_label.setText("Configuração: presente, mas DESATIVADA")
            self.conf_label.setStyleSheet(theme.status("neutral"))
        else:
            self.conf_label.setText(f"Configuração: ausente ({adblock.ADBLOCK_CONF_PATH})")
            self.conf_label.setStyleSheet(theme.status("neutral"))

        if st.get("conf_dir") == "ok":
            self.confdir_label.setText(st.get("conf_dir_message", ""))
            self.confdir_label.setStyleSheet(theme.status("ok"))
        else:
            self.confdir_label.setText(st.get("conf_dir_message", ""))
            self.confdir_label.setStyleSheet(theme.status("warn"))

        dns_code = st.get("dns_clients", "unknown")
        dns_msg = st.get("dns_message", "")
        self.dns_label.setText(dns_msg)
        dns_styles = {
            "ok": theme.status("ok"),
            "remote": theme.status("danger"),
            "partial": theme.status("warn"),
            "no_dhcp": theme.status("neutral"),
        }
        self.dns_label.setStyleSheet(dns_styles.get(dns_code, theme.status("neutral")))

        counts = adblock.cached_counts(adblock.load_config())
        total_cached = sum(counts.values())
        self.dl_status.setText(
            f"Última atualização das listas: {adblock.last_update()} "
            f"• fontes com cache: {sum(1 for v in counts.values() if v)}/{len(counts)} "
            f"• domínios em cache: {total_cached}"
        )

    # -------------------------------------------------------- Validação

    def _merged_domains(self) -> tuple[set[str], list[str], list[str]]:
        """Retorna (domínios_após_whitelist, erros, avisos)."""
        errors: list[str] = []
        warnings: list[str] = []

        raw_lines = [l for l in self.whitelist_edit.toPlainText().splitlines() if l.strip()]
        invalid_wl = [l.strip() for l in raw_lines if adblock.normalize_domain(l) is None]
        if invalid_wl:
            errors.append("Whitelist contém itens inválidos: " + ", ".join(invalid_wl[:10]))
        whitelist = [d for d in (adblock.normalize_domain(l) for l in raw_lines) if d]

        cached, counts = adblock.load_cached_domains(adblock.load_config())
        if not cached:
            errors.append("Nenhuma lista baixada — use o botão 'Baixar/atualizar listas'.")
        else:
            never = [s["name"] for s in adblock.load_config().sources if counts.get(s["url"], 0) == 0]
            if never:
                warnings.append("Fontes sem cache (ainda não baixadas ou com falha): " + ", ".join(never))

        merged = adblock.apply_whitelist(cached, whitelist)
        if cached and not merged:
            errors.append("A whitelist removeu todos os domínios da lista.")

        st = adblock.get_adblock_status()
        if st.get("conf_dir") != "ok":
            warnings.append(st.get("conf_dir_message", ""))
        if st.get("dns_clients") in {"remote", "partial"}:
            warnings.append(st.get("dns_message", ""))
        return merged, errors, warnings

    def validate_form(self) -> bool:
        statuses = check_dependencies(adblock.DEPENDENCIES)
        missing = missing_packages(statuses)
        merged, errors, warnings = self._merged_domains()
        if missing:
            errors.insert(0, f"Dependência ausente: {', '.join(missing)} (use 'Instalar dependência').")

        lines: list[str] = []
        if errors:
            lines.append("ERROS:")
            lines.extend(f"- {e}" for e in errors)
        if warnings:
            if lines:
                lines.append("")
            lines.append("AVISOS:")
            lines.extend(f"- {w}" for w in warnings)
        if not errors:
            if lines:
                lines.append("")
            lines.append(f"Validação OK — {len(merged)} domínios seriam bloqueados.")
        self.output.setPlainText("\n".join(lines))
        return not errors

    def generate_preview(self) -> None:
        merged, errors, warnings = self._merged_domains()
        statuses = check_dependencies(adblock.DEPENDENCIES)
        missing = missing_packages(statuses)
        if missing:
            errors.insert(0, f"Dependência ausente: {', '.join(missing)}.")
        if errors:
            self.validate_form()
            return

        plan = adblock.build_adblock_plan(merged)
        self._last_plan = plan
        config = adblock.load_config()
        st = adblock.get_adblock_status()

        content = adblock.generate_adblock_conf(merged)
        content_lines = content.splitlines()
        shown = content_lines[:40]
        omitted = len(content_lines) - len(shown)

        parts = [
            "PRÉVIA (nenhuma alteração aplicada)",
            f"Arquivo: {adblock.ADBLOCK_CONF_PATH}",
            f"Domínios a bloquear: {len(merged)} (fontes em cache, menos whitelist de {len(config.whitelist)})",
            f"Última atualização das listas: {adblock.last_update()}",
            f"Serviço dnsmasq: {st.get('service', '?')}",
            "",
            "Comandos (somente após confirmação + root):",
            *[f"- {' '.join(c)}" for c in plan.commands],
            "",
            "Conteúdo do arquivo (primeiras 40 linhas):",
            "----------------------------------------",
            *shown,
        ]
        if omitted > 0:
            parts.append(f"... (+ {omitted} linhas restantes)")
        parts.append("----------------------------------------")
        if warnings:
            parts.append("")
            parts.append("AVISOS:")
            parts.extend(f"- {w}" for w in warnings)
        self.output.setPlainText("\n".join(parts))

    # ---------------------------------------------------------- Aplicação

    def apply_plan(self) -> None:
        merged, errors, warnings = self._merged_domains()
        statuses = check_dependencies(adblock.DEPENDENCIES)
        missing = missing_packages(statuses)
        if missing:
            errors.insert(0, f"Dependência ausente: {', '.join(missing)}.")
        if errors:
            self.validate_form()
            QMessageBox.warning(self, "Validação", "Corrija os erros antes de aplicar.")
            return

        plan = adblock.build_adblock_plan(merged)
        self._last_plan = plan
        preview = adblock.generate_adblock_conf(merged)
        first_lines = "\n".join(preview.splitlines()[:15])

        confirm = QMessageBox(self)
        confirm.setIcon(QMessageBox.Icon.Question)
        confirm.setWindowTitle("Confirmar ativação do Adblock")
        confirm.setText(f"Ativar o bloqueio de {len(merged)} domínios agora?")
        confirm.setInformativeText(
            f"Arquivo: {adblock.ADBLOCK_CONF_PATH}\nServiço: dnsmasq.service\n\n"
            "Será feito backup (se existir), gravado o arquivo, validado com "
            "dnsmasq --test e o serviço será reiniciado (breve interrupção de DNS na rede).\n"
            "Nada será feito sem sua confirmação e senha de administrador."
        )
        confirm.setDetailedText(first_lines + ("\n..." if preview.count("\n") > 15 else ""))
        confirm.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        confirm.setDefaultButton(QMessageBox.StandardButton.No)
        if confirm.exec() != QMessageBox.StandardButton.Yes:
            return

        self._run_action(
            plan,
            success_msg="Adblock ativado. Clientes que usam este servidor como DNS passam a ter os domínios bloqueados.",
            refresh=True,
        )

    def disable_adblock(self) -> None:
        st = adblock.get_adblock_status()
        if st.get("conf") == "ausente":
            QMessageBox.information(self, "Adblock", "O adblock ainda não está configurado (arquivo ausente).")
            return
        if st.get("conf") == "desativado":
            QMessageBox.information(self, "Adblock", "O adblock já está desativado.")
            return
        confirm = QMessageBox(self)
        confirm.setIcon(QMessageBox.Icon.Question)
        confirm.setWindowTitle("Confirmar desativação do Adblock")
        confirm.setText("Remover as regras de bloqueio agora?")
        confirm.setInformativeText(
            f"Arquivo: {adblock.ADBLOCK_CONF_PATH}\n\n"
            "As regras serão removidas (o arquivo é mantido, apenas sem regras) e o "
            "dnsmasq será reiniciado. Você pode reativar quando quiser, sem baixar de novo."
        )
        confirm.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        confirm.setDefaultButton(QMessageBox.StandardButton.No)
        if confirm.exec() != QMessageBox.StandardButton.Yes:
            return
        self._run_action(
            adblock.build_disable_plan(),
            success_msg="Adblock desativado.",
            refresh=True,
        )

    def offer_install_dependency(self) -> None:
        statuses = check_dependencies(adblock.DEPENDENCIES)
        missing = missing_packages(statuses)
        if not missing:
            QMessageBox.information(self, "Dependências", "As dependências do Adblock já estão instaladas.")
            self.refresh_status()
            return
        plan = build_install_plan(missing)
        msg = (
            "Os seguintes pacotes são necessários para o módulo Adblock:\n\n"
            + "\n".join([f"- {s.dependency.package}: {s.dependency.reason}" for s in statuses if not s.installed])
            + "\n\nSerá executado (somente se você confirmar):\n"
            + " ".join(plan.command)
            + "\n\nNenhum pacote será instalado automaticamente. Deseja continuar?"
        )
        if QMessageBox.question(self, "Instalar dependências", msg) != QMessageBox.StandardButton.Yes:
            return
        install_action = ActionPlan(
            title="Instalar dependência do Adblock",
            description="Instala pacotes necessários para o Adblock (pacman).",
            commands=[plan.command],
            writes=[],
            requires_root=True,
            risk="medium",
            restore_on_failure=False,
        )
        self._run_action(install_action, success_msg="Instalação concluída (veja o resultado).", refresh=True)

    def _run_action(self, plan: ActionPlan, success_msg: str, refresh: bool = False) -> None:
        res = run_plan_privileged(plan)
        out = [
            f"Comando: {'pkexec ...' if not is_root() else 'execução direta (root)'}",
            f"Código de saída: {res.returncode}",
            "",
        ]
        if res.stdout.strip():
            out.append("SAÍDA:")
            out.append(res.stdout.rstrip())
        if res.stderr.strip():
            out.append("ERROS:")
            out.append(res.stderr.rstrip())
        out.append("")
        if res.returncode == 0:
            out.append(success_msg)
        else:
            out.append("Falha. Se o backup foi restaurado pelo helper, ele será indicado na saída acima.")
        self.output.setPlainText("\n".join(out))
        if refresh:
            self.refresh_status()
