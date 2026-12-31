from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget


class DashboardPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)

        title = QLabel("Visão geral")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Configure serviços do servidor Arch com segurança. Nada é alterado sem confirmação.")
        subtitle.setObjectName("muted")
        subtitle.setWordWrap(True)

        card = QFrame()
        card.setObjectName("card")
        card_l = QVBoxLayout(card)
        card_l.addWidget(QLabel("Status rápido (MVP)"))
        card_l.addWidget(QLabel("• DHCP: não configurado"))
        card_l.addWidget(QLabel("• Samba: não configurado"))
        card_l.addWidget(QLabel("• Firewall (nftables): não verificado"))
        card_l.addWidget(QLabel("• Ações privilegiadas: exigem pkexec + confirmação"))

        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addWidget(card)
        layout.addStretch(1)
