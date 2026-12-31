from __future__ import annotations

import json
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from archserver.core.dependencies import check_dependencies
from archserver.services.diagnostics import (
    DEPENDENCIES,
    DiagnosticReport,
    build_diagnostic_report,
    report_to_json,
    report_to_text,
    run_connectivity_tests,
    sanitize_report_dict,
    service_logs,
    service_status,
)


SERVICES = [
    ("dnsmasq (DHCP)", "dnsmasq.service"),
    ("smb (Samba)", "smb.service"),
    ("nmb (Samba)", "nmb.service"),
    ("nftables (Firewall)", "nftables.service"),
    ("NetworkManager (Rede)", "NetworkManager.service"),
    ("systemd-networkd (Rede)", "systemd-networkd.service"),
]


class _Worker(QObject):
    finished = Signal(object)
    failed = Signal(str)


class DiagnosticsPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._report: DiagnosticReport | None = None
        self._cancel_flag = {"cancelled": False}
        self._thread: threading.Thread | None = None
        self._worker: _Worker | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(14)

        title = QLabel("Diagnóstico")
        title.setObjectName("pageTitle")
        hint = QLabel("Diagnóstico somente leitura. Não corrige, não instala, não altera serviços/configurações.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)

        # actions
        actions = QHBoxLayout()
        self.run_all_btn = QPushButton("Executar diagnóstico geral")
        self.run_all_btn.setObjectName("secondary")
        self.run_all_btn.clicked.connect(self.run_general)
        self.run_conn_btn = QPushButton("Testar conectividade")
        self.run_conn_btn.setObjectName("secondary")
        self.run_conn_btn.clicked.connect(self.run_connectivity)
        self.cancel_btn = QPushButton("Cancelar testes")
        self.cancel_btn.setObjectName("secondary")
        self.cancel_btn.clicked.connect(self.cancel_tests)
        self.export_txt_btn = QPushButton("Exportar TXT")
        self.export_txt_btn.setObjectName("secondary")
        self.export_txt_btn.clicked.connect(self.export_txt)
        self.export_json_btn = QPushButton("Exportar JSON")
        self.export_json_btn.setObjectName("secondary")
        self.export_json_btn.clicked.connect(self.export_json)
        for b in [self.run_all_btn, self.run_conn_btn, self.cancel_btn, self.export_txt_btn, self.export_json_btn]:
            actions.addWidget(b)
        actions.addStretch(1)

        # connectivity options
        conn_card = QFrame(); conn_card.setObjectName("card")
        conn_l = QHBoxLayout(conn_card)
        conn_l.setContentsMargins(18, 12, 18, 12)
        conn_l.addWidget(QLabel("Teste TCP opcional:"))
        self.host_input = QLineEdit(); self.host_input.setPlaceholderText("host/IP (opcional)")
        self.port_input = QLineEdit(); self.port_input.setPlaceholderText("porta")
        self.port_input.setMaximumWidth(100)
        conn_l.addWidget(self.host_input, 1)
        conn_l.addWidget(self.port_input)
        conn_note = QLabel("Testes usam timeout curto. Ausência de Internet não é falha geral.")
        conn_note.setObjectName("muted")
        conn_l.addWidget(conn_note)

        # service logs/status
        svc_card = QFrame(); svc_card.setObjectName("card")
        svc_l = QHBoxLayout(svc_card)
        svc_l.setContentsMargins(18, 12, 18, 12)
        svc_l.addWidget(QLabel("Serviço:"))
        self.service = QComboBox()
        for label, value in SERVICES:
            self.service.addItem(label, value)
        self.btn_status = QPushButton("Status")
        self.btn_status.setObjectName("secondary")
        self.btn_status.clicked.connect(self.show_status)
        self.btn_logs = QPushButton("Logs")
        self.btn_logs.setObjectName("secondary")
        self.btn_logs.clicked.connect(self.show_logs)
        self.btn_deps = QPushButton("Dependências")
        self.btn_deps.setObjectName("secondary")
        self.btn_deps.clicked.connect(self.show_deps)
        svc_l.addWidget(self.service, 1)
        svc_l.addWidget(self.btn_status)
        svc_l.addWidget(self.btn_logs)
        svc_l.addWidget(self.btn_deps)

        # output
        out_card = QFrame(); out_card.setObjectName("card")
        out_l = QVBoxLayout(out_card)
        out_l.setContentsMargins(18, 18, 18, 18)
        out_l.setSpacing(8)
        self.status_label = QLabel("Pronto. Nenhum diagnóstico executado ainda.")
        self.status_label.setObjectName("muted")
        self.output = QTextBrowser()
        self.output.setObjectName("output")
        self.output.setMinimumHeight(420)
        self.output.setPlainText("Clique em 'Executar diagnóstico geral' para gerar um relatório.")
        out_l.addWidget(self.status_label)
        out_l.addWidget(self.output)

        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addLayout(actions)
        layout.addWidget(conn_card)
        layout.addWidget(svc_card)
        layout.addWidget(out_card, 1)

    def _set_busy(self, busy: bool, msg: str = "") -> None:
        for b in [self.run_all_btn, self.run_conn_btn, self.export_txt_btn, self.export_json_btn]:
            b.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy)
        if msg:
            self.status_label.setText(msg)

    def cancel_tests(self) -> None:
        self._cancel_flag["cancelled"] = True
        self.status_label.setText("Cancelamento solicitado...")

    def _run_bg(self, fn, on_done):
        if self._thread and self._thread.is_alive():
            return
        self._cancel_flag = {"cancelled": False}
        self._worker = _Worker()
        self._worker.finished.connect(on_done)
        self._worker.failed.connect(self._on_failed)

        def task():
            try:
                res = fn(self._cancel_flag)
                self._worker.finished.emit(res)
            except Exception as e:
                self._worker.failed.emit(str(e))

        self._thread = threading.Thread(target=task, daemon=True)
        self._thread.start()

    def _on_failed(self, msg: str) -> None:
        self._set_busy(False, "Falha ao executar diagnóstico.")
        self.output.setPlainText(f"Erro: {msg}")
        self._thread = None
        self._worker = None

    def run_general(self) -> None:
        self._set_busy(True, "Executando diagnóstico geral...")

        def work(cancel_flag):
            conn = run_connectivity_tests(self.host_input.text(), self.port_input.text(), cancel_flag)
            report = build_diagnostic_report(conn)
            return report

        def done(report):
            self._report = report
            self._set_busy(False, f"Diagnóstico concluído em {report.generated_at}.")
            self.output.setPlainText(report_to_text(report))
            self._thread = None
            self._worker = None

        self._run_bg(work, done)

    def run_connectivity(self) -> None:
        self._set_busy(True, "Executando testes de conectividade...")

        def work(cancel_flag):
            conn = run_connectivity_tests(self.host_input.text(), self.port_input.text(), cancel_flag)
            report = build_diagnostic_report(conn)
            # keep only connectivity-focused view? but report is fine
            return report

        def done(report):
            self._report = report
            self._set_busy(False, f"Testes de conectividade concluídos em {report.generated_at}.")
            lines = ["TESTES DE CONECTIVIDADE", ""]
            for c in report.connectivity:
                lines.append(f"[{c['status'].upper()}] {c['name']}: {c['message']}")
                if c.get('detail'):
                    lines.append(f"  detalhe: {c['detail']}")
            self.output.setPlainText("\n".join(lines))
            self._thread = None
            self._worker = None

        self._run_bg(work, done)

    def _ensure_report(self) -> DiagnosticReport | None:
        if self._report is None:
            QMessageBox.warning(self, "Relatório", "Execute o diagnóstico primeiro.")
            return None
        return self._report

    def _export_dir(self) -> Path:
        try:
            from archserver.core.settings import load_settings
            p = Path(load_settings().export_dir).expanduser()
            return p if str(p).strip() else Path.home()
        except Exception:
            return Path.home()

    def export_txt(self) -> None:
        report = self._ensure_report()
        if not report:
            return
        base = self._export_dir() / "archserver-diagnostico.txt"
        path, _ = QFileDialog.getSaveFileName(self, "Exportar relatório TXT", str(base), "Text (*.txt)")
        if not path:
            return
        Path(path).write_text(report_to_text(report), encoding="utf-8")
        self.status_label.setText(f"Relatório TXT exportado: {path}")

    def export_json(self) -> None:
        report = self._ensure_report()
        if not report:
            return
        base = self._export_dir() / "archserver-diagnostico.json"
        path, _ = QFileDialog.getSaveFileName(self, "Exportar relatório JSON", str(base), "JSON (*.json)")
        if not path:
            return
        data = json.loads(report_to_json(report))
        data = sanitize_report_dict(data)
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        self.status_label.setText(f"Relatório JSON exportado: {path}")

    # service quick actions (existing)
    def _selected_service(self) -> str:
        return str(self.service.currentData() or self.service.currentText())

    def show_status(self) -> None:
        svc = self._selected_service()
        res = service_status(svc)
        if res is None:
            self.output.setPlainText("systemctl não encontrado. Não foi possível consultar status.")
            return
        self.output.setPlainText(f"$ systemctl status {svc} --no-pager -l\n\n{(res.stdout or res.stderr).strip()}")

    def show_logs(self) -> None:
        svc = self._selected_service()
        res = service_logs(svc)
        if res is None:
            self.output.setPlainText("journalctl não encontrado. Não foi possível consultar logs.")
            return
        self.output.setPlainText(f"$ journalctl -u {svc} -n 80 --no-pager\n\n{(res.stdout or res.stderr).strip()}")

    def show_deps(self) -> None:
        statuses = check_dependencies(DEPENDENCIES)
        lines = ["Dependências do módulo Diagnóstico:"]
        for st in statuses:
            mark = "OK" if st.installed else "FALTA"
            lines.append(f"- [{mark}] {st.dependency.command or st.dependency.package}: {st.dependency.reason} ({st.detail})")
        self.output.setPlainText("\n".join(lines))
