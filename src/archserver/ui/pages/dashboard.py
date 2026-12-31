from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from archserver.core.status import DashboardSnapshot, collect_dashboard_snapshot
from archserver.ui import theme


class _StatusWorker(QObject):
    finished = Signal(object)
    failed = Signal(str)


class DashboardPage(QWidget):
    def __init__(self, navigate=None) -> None:
        super().__init__()
        self._navigate = navigate
        self._thread: QThread | None = None
        self._worker: _StatusWorker | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(14)

        title = QLabel("Visão geral")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Painel do servidor. Consultas em modo leitura; nada é alterado automaticamente.")
        subtitle.setObjectName("muted")
        subtitle.setWordWrap(True)

        top = QHBoxLayout()
        self.refresh_btn = QPushButton("Atualizar status")
        self.refresh_btn.setObjectName("secondary")
        self.refresh_btn.clicked.connect(self.refresh_status)
        self.last_update = QLabel("Última atualização: nunca")
        self.last_update.setObjectName("muted")
        top.addWidget(self.refresh_btn)
        top.addWidget(self.last_update)
        top.addStretch(1)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.container = QWidget()
        self.container_l = QVBoxLayout(self.container)
        self.container_l.setContentsMargins(0, 0, 0, 0)
        self.container_l.setSpacing(12)
        self.scroll.setWidget(self.container)

        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addLayout(top)
        layout.addWidget(self.scroll, 1)

        QTimer.singleShot(0, self.refresh_status)

    def set_navigate(self, navigate) -> None:
        self._navigate = navigate

    def _clear(self) -> None:
        while self.container_l.count():
            item = self.container_l.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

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

    def _badge(self, state: str, label: str) -> QLabel:
        bg, fg = theme.badge(state)
        b = QLabel(label)
        b.setAlignment(Qt.AlignmentFlag.AlignCenter)
        b.setFixedHeight(26)
        b.setStyleSheet(
            f"background:{bg}; color:{fg}; padding:0 10px; border-radius:9px; "
            "font-weight:700; font-size:12px;"
        )
        return b

    def refresh_status(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self.refresh_btn.setEnabled(False)
        self.refresh_btn.setText("Atualizando...")
        self._worker = _StatusWorker()
        self._worker.finished.connect(self._on_snapshot)
        self._worker.failed.connect(self._on_error)

        def task():
            try:
                snap = collect_dashboard_snapshot()
                self._worker.finished.emit(snap)
            except Exception as e:
                self._worker.failed.emit(str(e))

        self._thread = threading.Thread(target=task, daemon=True)
        self._thread.start()

    def _cleanup_worker(self) -> None:
        self._worker = None
        self._thread = None
        self.refresh_btn.setEnabled(True)
        self.refresh_btn.setText("Atualizar status")

    def _on_error(self, msg: str) -> None:
        self._cleanup_worker()
        self._clear()
        card, l = self._card("Erro ao coletar status")
        lbl = QLabel(f"Não foi possível coletar o status: {msg}")
        lbl.setWordWrap(True)
        lbl.setStyleSheet(theme.status("danger"))
        l.addWidget(lbl)
        self.container_l.addWidget(card)
        self.container_l.addStretch(1)
        self.last_update.setText("Última atualização: falha")

    def _on_snapshot(self, snap: DashboardSnapshot) -> None:
        self._cleanup_worker()
        self._clear()

        # summary
        summary, sl = self._card("Estado geral")
        sl.addWidget(self._line(f"Privilégio: {snap.privilege}"))
        sl.addWidget(self._line(f"Gerenciador de rede: {snap.network_manager}"))
        sl.addWidget(self._line(f"Gateway padrão: {snap.gateway or '(não detectado)'}"))
        counts = {"operational": 0, "stopped": 0, "missing": 0, "error": 0, "attention": 0, "not_configured": 0}
        for m in snap.modules:
            counts[m.state] = counts.get(m.state, 0) + 1
        summary_line = (
            f"Módulos: {counts.get('operational',0)} operacional(is), {counts.get('stopped',0)} parado(s), "
            f"{counts.get('missing',0)} com dependência ausente, {counts.get('error',0)} com erro"
        )
        sl.addWidget(self._line(summary_line))
        self.container_l.addWidget(summary)

        # modules
        modules_card, ml = self._card("Módulos")
        for m in snap.modules:
            row = QHBoxLayout()
            name = QLabel(m.name)
            name.setObjectName("itemTitle")
            badge = self._badge(m.state, m.label)
            detail = QLabel(m.detail)
            detail.setObjectName("muted")
            detail.setWordWrap(True)
            btn = QPushButton("Abrir")
            btn.setObjectName("secondary")
            btn.setFixedWidth(90)
            key = m.key
            btn.clicked.connect(lambda _=False, k=key: self._go(k))
            row.addWidget(name, 1)
            row.addWidget(badge)
            row.addWidget(btn)
            ml.addLayout(row)
            ml.addWidget(detail)
        self.container_l.addWidget(modules_card)

        # interfaces
        net_card, nl = self._card("Interfaces de rede")
        if not snap.interfaces:
            nl.addWidget(self._line("Nenhuma interface detectada (além de lo)."))
        for iface in snap.interfaces:
            nl.addWidget(self._line(f"• {iface['name']}  [{iface['state']}]  {iface['addresses']}"))
        net_btn = QPushButton("Abrir Rede")
        net_btn.setObjectName("secondary")
        net_btn.setFixedWidth(120)
        net_btn.clicked.connect(lambda: self._go("network"))
        nl.addWidget(net_btn)
        self.container_l.addWidget(net_card)

        # alerts
        alerts_card, al = self._card("Alertas")
        if not snap.alerts and not snap.errors:
            al.addWidget(self._line("Nenhum alerta no momento."))
        for a in snap.alerts:
            row = QHBoxLayout()
            color = theme.alert_color(a.level)
            lbl = QLabel(f"[{a.module}] {a.message}")
            lbl.setWordWrap(True)
            lbl.setStyleSheet(f"color: {color};")
            btn = QPushButton("Ir")
            btn.setObjectName("secondary")
            btn.setFixedWidth(60)
            k = a.module_key
            btn.clicked.connect(lambda _=False, key=k: self._go(key))
            row.addWidget(lbl, 1)
            row.addWidget(btn)
            al.addLayout(row)
        for e in snap.errors:
            lbl = QLabel(f"[Erro de consulta] {e}")
            lbl.setWordWrap(True)
            lbl.setStyleSheet(theme.status("danger"))
            al.addWidget(lbl)
        self.container_l.addWidget(alerts_card)

        self.container_l.addStretch(1)
        self.last_update.setText(f"Última atualização: {snap.generated_at}")

    def _line(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setObjectName("muted")
        return lbl

    def _go(self, key: str) -> None:
        if callable(self._navigate):
            self._navigate(key)
