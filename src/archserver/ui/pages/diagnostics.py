from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout, QWidget


class DiagnosticsPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        title = QLabel("Diagnóstico")
        title.setObjectName("pageTitle")
        hint = QLabel("Verifica status, logs e causas comuns quando um serviço não sobe.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        card = QFrame(); card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.addWidget(QLabel("• systemctl status / journalctl"))
        cl.addWidget(QLabel("• Conflito de porta/interface"))
        cl.addWidget(QLabel("• Validação de sintaxe de config"))
        cl.addWidget(QPushButton("Rodar verificação (em breve)"))
        layout.addWidget(title); layout.addWidget(hint); layout.addWidget(card); layout.addStretch(1)
