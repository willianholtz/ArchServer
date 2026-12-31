from __future__ import annotations

import os
import shutil
import subprocess

from PySide6.QtCore import QSize, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from archserver.core.privileged import PrivilegeError, helper_path
from archserver.core.system import is_root
from archserver.ui import theme
from archserver.ui.icons import module_icon
from archserver.ui.pages.dashboard import DashboardPage
from archserver.ui.pages.dhcp import DhcpPage
from archserver.ui.pages.adblock import AdblockPage
from archserver.ui.pages.samba import SambaPage
from archserver.ui.pages.firewall import FirewallPage
from archserver.ui.pages.network import NetworkPage
from archserver.ui.pages.diagnostics import DiagnosticsPage
from archserver.ui.pages.settings import SettingsPage
from archserver.ui.pages.help import HelpPage


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("ArchServer")
        self.setWindowIcon(QIcon.fromTheme("preferences-system-network-server"))
        self.resize(1180, 760)

        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        side = QFrame()
        side.setFixedWidth(250)
        side.setObjectName("sidebarFrame")
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(16, 20, 16, 16)
        side_layout.setSpacing(8)

        title = QLabel("ArchServer")
        title.setObjectName("brand")
        subtitle = QLabel("Gerencie seu servidor Arch")
        subtitle.setObjectName("brandSub")
        subtitle.setWordWrap(True)

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("sidebar")
        self._nav_keys = ["dashboard", "dhcp", "adblock", "samba", "firewall", "network", "diagnostics", "settings", "help"]
        labels = ["Visão geral", "DHCP", "Adblock (DNS)", "Samba", "Firewall (nftables)", "Rede", "Diagnóstico", "Configurações", "Ajuda / Sobre"]
        self.sidebar.setIconSize(QSize(18, 18))
        for key, name in zip(self._nav_keys, labels):
            item = QListWidgetItem(name)
            item.setIcon(module_icon(key, theme.tok("text_muted")))
            item.setSizeHint(QSize(0, 38))
            self.sidebar.addItem(item)

        self.root_badge = QLabel()
        self.root_badge.setWordWrap(True)
        self._privilege_granted = False
        self._priv_pending: subprocess.Popen | None = None
        self._priv_timer: QTimer | None = None
        self._refresh_root_badge()

        self.root_btn = QPushButton("Conceder privilégio (pkexec)")
        self.root_btn.setObjectName("secondary")
        self.root_btn.clicked.connect(self._request_privilege)
        if is_root():
            self.root_btn.setEnabled(False)
            self.root_btn.setText("Executando como root")

        side_layout.addWidget(title)
        side_layout.addWidget(subtitle)
        side_layout.addSpacing(8)
        side_layout.addWidget(self.root_badge)
        side_layout.addWidget(self.root_btn)
        side_layout.addSpacing(10)
        side_layout.addWidget(self.sidebar, 1)

        footer = QLabel("Local • nada é alterado sem confirmação")
        footer.setObjectName("muted")
        footer.setWordWrap(True)
        side_layout.addWidget(footer)

        self.stack = QStackedWidget()
        self.pages = [
            DashboardPage(navigate=self.navigate_to),
            DhcpPage(),
            AdblockPage(),
            SambaPage(),
            FirewallPage(),
            NetworkPage(),
            DiagnosticsPage(),
            SettingsPage(),
            HelpPage(),
        ]
        for p in self.pages:
            self.stack.addWidget(p)

        self.sidebar.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.sidebar.setCurrentRow(0)

        layout.addWidget(side)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

    def navigate_to(self, key: str) -> None:
        if key in self._nav_keys:
            self.sidebar.setCurrentRow(self._nav_keys.index(key))

    def _refresh_root_badge(self) -> None:
        if is_root():
            self.root_badge.setText("Modo: ROOT (sessão completa)")
            self.root_badge.setStyleSheet(theme.status("ok"))
        elif self._privilege_granted:
            self.root_badge.setText("Modo: privilégio concedido — sem nova senha")
            self.root_badge.setStyleSheet(theme.status("ok"))
        else:
            self.root_badge.setText("Modo: usuário comum — pede senha por ação")
            self.root_badge.setStyleSheet(theme.status("warn"))

    def _request_privilege(self) -> None:
        """Pede autorização Polkit uma única vez, na MESMA janela (sem reabrir o app).

        A GUI nunca roda como root: o privilégio fica por conta do helper
        (`pkexec helper --apply`), que é chamado por ação. Este fluxo só
        pré-autoriza via `--probe` para que as próximas ações não peçam senha
        de novo (a política usa `auth_admin_keep`).
        """
        if is_root() or self._priv_pending is not None:
            return
        pkexec = shutil.which("pkexec")
        if not pkexec:
            QMessageBox.warning(self, "pkexec não encontrado", "Instale o polkit/pkexec para conceder privilégios.")
            return
        try:
            helper = helper_path()
        except PrivilegeError as e:
            QMessageBox.warning(self, "Helper privilegiado", str(e))
            return
        if not os.path.exists(helper):
            QMessageBox.warning(self, "Helper não encontrado", f"Helper privilegiado não encontrado:\n{helper}")
            return

        try:
            proc = subprocess.Popen(
                [pkexec, helper, "--probe"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        except Exception as e:
            QMessageBox.critical(self, "Falha ao pedir privilégio", f"Não foi possível solicitar autorização:\n{e}")
            return

        self._priv_pending = proc
        self.root_btn.setEnabled(False)
        self.root_btn.setText("Aguardando autorização...")
        self.root_badge.setText("Modo: aguardando autorização...")
        self.root_badge.setStyleSheet(theme.status("info"))

        timer = QTimer(self)
        timer.setInterval(300)
        timer.timeout.connect(lambda: self._poll_privilege(proc, timer))
        timer.start()
        self._priv_timer = timer

    def _poll_privilege(self, proc: subprocess.Popen, timer: QTimer) -> None:
        code = proc.poll()
        if code is None:
            # Diálogo de autenticação ainda aberto — mantém a janela viva.
            return
        timer.stop()
        self._priv_timer = None
        self._priv_pending = None
        try:
            out = ((proc.stdout.read() or "") + (proc.stderr.read() or "")).strip()
        except Exception:
            out = ""

        if code == 0:
            self._privilege_granted = True
            self._refresh_root_badge()
            self.root_btn.setEnabled(False)
            self.root_btn.setText("Privilégio concedido")
            return

        if code == 126:
            detail = "Autorização negada pelo administrador."
        elif code == 127:
            detail = "Comando/helper não encontrado."
        else:
            detail = f"pkexec saiu com código {code}."
        if out:
            detail += f"\n\nDetalhe:\n{out}"
        QMessageBox.warning(self, "Autorização não concedida", detail)
        self._refresh_root_badge()
        self.root_btn.setEnabled(True)
        self.root_btn.setText("Conceder privilégio (pkexec)")
