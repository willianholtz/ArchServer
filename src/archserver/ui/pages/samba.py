from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout, QWidget


class SambaPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        title = QLabel("Samba")
        title.setObjectName("pageTitle")
        hint = QLabel("Compartilhamentos, usuários/permissões e veto de pastas. (MVP: estrutura da tela)")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        card = QFrame(); card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.addWidget(QLabel("• Criar/editar compartilhamentos"))
        cl.addWidget(QLabel("• Veto de pastas/arquivos (veto files)"))
        cl.addWidget(QLabel("• Validar config (testparm) antes de aplicar"))
        cl.addWidget(QPushButton("Novo compartilhamento (em breve)"))
        layout.addWidget(title); layout.addWidget(hint); layout.addWidget(card); layout.addStretch(1)
