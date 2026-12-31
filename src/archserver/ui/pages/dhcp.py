from __future__ import annotations

from PySide6.QtWidgets import QFrame, QFormLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget


class DhcpPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        title = QLabel("DHCP")
        title.setObjectName("pageTitle")
        hint = QLabel("Crie um servidor DHCP de forma simples. Aplicação só acontece após confirmação (root).")
        hint.setObjectName("muted")
        hint.setWordWrap(True)

        card = QFrame(); card.setObjectName("card")
        form = QFormLayout(card)
        self.iface = QLineEdit(); self.iface.setPlaceholderText("ex.: enp1s0")
        self.start = QLineEdit("192.168.1.100")
        self.end = QLineEdit("192.168.1.200")
        self.gateway = QLineEdit("192.168.1.1")
        self.dns = QLineEdit("1.1.1.1")
        form.addRow("Interface", self.iface)
        form.addRow("Faixa inicial", self.start)
        form.addRow("Faixa final", self.end)
        form.addRow("Gateway", self.gateway)
        form.addRow("DNS", self.dns)
        self.preview = QPushButton("Gerar prévia (não aplica)")
        form.addRow(self.preview)

        layout.addWidget(title); layout.addWidget(hint); layout.addWidget(card); layout.addStretch(1)
