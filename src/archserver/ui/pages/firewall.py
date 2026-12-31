from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout, QWidget


class FirewallPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        title = QLabel("Firewall (nftables)")
        title.setObjectName("pageTitle")
        hint = QLabel("Gerencie regras nftables e bloqueio de sites. Nada aplicado sem confirmação (root).")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        card = QFrame(); card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.addWidget(QLabel("• Abrir/fechar portas"))
        cl.addWidget(QLabel("• Bloqueio de sites/domínios (lista)"))
        cl.addWidget(QLabel("• Prévia das regras antes de aplicar"))
        cl.addWidget(QPushButton("Nova regra (em breve)"))
        layout.addWidget(title); layout.addWidget(hint); layout.addWidget(card); layout.addStretch(1)
