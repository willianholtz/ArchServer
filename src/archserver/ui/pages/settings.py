from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from archserver import __version__
from archserver.core.settings import AppSettings, config_path, load_settings, save_settings


class SettingsPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._settings = load_settings()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(14)

        title = QLabel("Configurações")
        title.setObjectName("pageTitle")
        hint = QLabel("Preferências locais do aplicativo (XDG). Não armazena senhas/tokens.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)

        card = QFrame(); card.setObjectName("card")
        form = QFormLayout(card)
        form.setContentsMargins(18, 18, 18, 18)
        form.setSpacing(10)

        self.maximized = QCheckBox("Iniciar maximizado")
        self.theme = QComboBox()
        self.theme.addItem("Seguir sistema", "system")
        self.theme.addItem("Claro", "light")
        self.theme.addItem("Escuro", "dark")
        self.confirm_admin = QCheckBox("Confirmar antes de operações administrativas")
        self.export_dir = QLineEdit()
        self.export_dir.setPlaceholderText("Diretório para exportação de relatórios")
        browse = QPushButton("Escolher...")
        browse.setObjectName("secondary")
        browse.clicked.connect(self.pick_export_dir)
        export_row = QHBoxLayout()
        export_row.addWidget(self.export_dir, 1)
        export_row.addWidget(browse)

        form.addRow("Janela", self.maximized)
        form.addRow("Tema", self.theme)
        form.addRow("Segurança", self.confirm_admin)
        form.addRow("Exportação", export_row)

        btns = QHBoxLayout()
        save = QPushButton("Salvar configurações")
        save.clicked.connect(self.save)
        reset = QPushButton("Restaurar padrões")
        reset.setObjectName("secondary")
        reset.clicked.connect(self.reset_defaults)
        btns.addWidget(save)
        btns.addWidget(reset)
        btns.addStretch(1)
        form.addRow("", btns)

        # info
        info = QFrame(); info.setObjectName("card")
        il = QVBoxLayout(info)
        il.setContentsMargins(18, 18, 18, 18)
        il.setSpacing(6)
        il.addWidget(self._label("Informações do aplicativo", True))
        il.addWidget(self._label(f"Nome: ArchServer"))
        il.addWidget(self._label(f"Versão: {__version__}"))
        il.addWidget(self._label("Licença: MIT"))
        il.addWidget(self._label("Tecnologias: Python + PySide6 (Qt6)"))
        il.addWidget(self._label("Repositório: https://github.com/willianholtz/ArchServer (quando público)"))
        il.addWidget(self._label(f"Arquivo de configuração: {config_path()}"))

        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addWidget(card)
        layout.addWidget(info)
        layout.addStretch(1)
        self._load_to_form()

    def _label(self, text: str, bold: bool = False) -> QLabel:
        l = QLabel(text)
        l.setWordWrap(True)
        if bold:
            l.setObjectName("cardTitle")
        else:
            l.setObjectName("muted")
        return l

    def _load_to_form(self) -> None:
        s = self._settings
        self.maximized.setChecked(s.start_maximized)
        idx = self.theme.findData(s.theme)
        if idx >= 0:
            self.theme.setCurrentIndex(idx)
        self.confirm_admin.setChecked(s.confirm_admin_actions)
        self.export_dir.setText(s.export_dir)

    def _from_form(self) -> AppSettings:
        return AppSettings(
            start_maximized=self.maximized.isChecked(),
            theme=str(self.theme.currentData() or "system"),
            confirm_admin_actions=self.confirm_admin.isChecked(),
            export_dir=self.export_dir.text().strip() or str(load_settings().export_dir),
        )

    def pick_export_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Escolher diretório de exportação", self.export_dir.text().strip() or "")
        if d:
            self.export_dir.setText(d)

    def save(self) -> None:
        try:
            self._settings = self._from_form()
            p = save_settings(self._settings)
            QMessageBox.information(self, "Configurações", f"Configurações salvas em:\n{p}\n\nTema/maximizado são aplicados na próxima abertura.")
        except Exception as e:
            QMessageBox.warning(self, "Erro", f"Não foi possível salvar: {e}")

    def reset_defaults(self) -> None:
        self._settings = AppSettings()
        self._load_to_form()
        QMessageBox.information(self, "Configurações", "Padrões restaurados no formulário (clique em Salvar para persistir).")
