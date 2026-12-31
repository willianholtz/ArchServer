from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from archserver.ui.pages.dashboard import DashboardPage
from archserver.ui.pages.dhcp import DhcpPage
from archserver.ui.pages.samba import SambaPage
from archserver.ui.pages.firewall import FirewallPage
from archserver.ui.pages.diagnostics import DiagnosticsPage


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("ArchServer")
        self.resize(1100, 700)

        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.sidebar = QListWidget()
        self.sidebar.setFixedWidth(220)
        self.sidebar.setFrameShape(QFrame.NoFrame)
        for name in ["Visão geral", "DHCP", "Samba", "Firewall (nftables)", "Diagnóstico"]:
            QListWidgetItem(name, self.sidebar)

        self.stack = QStackedWidget()
        self.pages = [
            DashboardPage(),
            DhcpPage(),
            SambaPage(),
            FirewallPage(),
            DiagnosticsPage(),
        ]
        for p in self.pages:
            self.stack.addWidget(p)

        self.sidebar.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.sidebar.setCurrentRow(0)

        side_wrap = QVBoxLayout()
        side_wrap.setContentsMargins(12, 12, 12, 12)
        side_wrap.setSpacing(10)
        title = QLabel("ArchServer")
        title.setStyleSheet("font-size: 22px; font-weight: 700;")
        subtitle = QLabel("Gerencie seu servidor Arch")
        subtitle.setStyleSheet("color: #666;")
        side_box = QWidget()
        side_box.setLayout(side_wrap)
        side_wrap.addWidget(title)
        side_wrap.addWidget(subtitle)
        side_wrap.addWidget(self.sidebar, 1)

        layout.addWidget(side_box)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.setStyleSheet(
            """
            QMainWindow { background: #f6f7f9; }
            QListWidget { background: transparent; font-size: 14px; }
            QListWidget::item { padding: 10px 8px; border-radius: 8px; }
            QListWidget::item:selected { background: #e7eefc; color: #1f4fbf; }
            QLabel#pageTitle { font-size: 26px; font-weight: 700; }
            QLabel#muted { color: #666; }
            QFrame#card { background: white; border: 1px solid #e6e8eb; border-radius: 12px; }
            """
        )
