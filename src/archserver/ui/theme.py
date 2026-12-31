"""Tokens visuais globais do ArchServer (FASE 12).

Este módulo é a única fonte de cores/estilos visuais. A aplicação inteira
deve consultar `tok()`, `status()`, `badge()` e `stylesheet()` em vez de
escrever cores fixas (hardcoded), para que tema claro/escuro/sistema
permanentemente coerentes.
"""

from __future__ import annotations

from string import Template

from PySide6.QtGui import QColor, QPalette

# ---------------------------------------------------------------------------
# Tokens de cor
# ---------------------------------------------------------------------------

LIGHT: dict[str, str] = {
    "bg": "#f4f6fa",
    "surface": "#ffffff",
    "surface_alt": "#f8fafc",
    "border": "#e5e9f0",
    "border_strong": "#cfd6e0",
    "text": "#1f2937",
    "text_muted": "#5b6472",
    "text_faint": "#94a0b1",
    "accent": "#2563eb",
    "accent_hover": "#1d4ed8",
    "accent_pressed": "#1e40af",
    "accent_soft": "#dbeafe",
    "on_accent": "#ffffff",
    "focus": "#93c5fd",
    "ok": "#15803d",
    "ok_bg": "#dcfce7",
    "warn": "#b45309",
    "warn_bg": "#fef3c7",
    "danger": "#b91c1c",
    "danger_bg": "#fee2e2",
    "danger_solid": "#b91c1c",
    "info": "#1d4ed8",
    "info_bg": "#dbeafe",
    "neutral": "#4b5563",
    "neutral_bg": "#f3f4f6",
    "sidebar_bg": "#eef2f8",
    "sidebar_hover": "#e2e9f4",
    "selection_bg": "#dbeafe",
    "selection_fg": "#1d4ed8",
    "code_bg": "#fbfcfe",
}

DARK: dict[str, str] = {
    "bg": "#1b1d21",
    "surface": "#26282d",
    "surface_alt": "#2d3036",
    "border": "#383c44",
    "border_strong": "#4a4f59",
    "text": "#e6e8ec",
    "text_muted": "#a0a7b4",
    "text_faint": "#767d8b",
    "accent": "#3b82f6",
    "accent_hover": "#2563eb",
    "accent_pressed": "#1d4ed8",
    "accent_soft": "#1e3a5f",
    "on_accent": "#ffffff",
    "focus": "#60a5fa",
    "ok": "#4ade80",
    "ok_bg": "#14351f",
    "warn": "#fbbf24",
    "warn_bg": "#3a2f14",
    "danger": "#f87171",
    "danger_bg": "#3d1c1c",
    "danger_solid": "#b91c1c",
    "info": "#93c5fd",
    "info_bg": "#1e3a5f",
    "neutral": "#cbd5e1",
    "neutral_bg": "#2f3238",
    "sidebar_bg": "#212429",
    "sidebar_hover": "#2b2e34",
    "selection_bg": "#1e3a5f",
    "selection_fg": "#bfdbfe",
    "code_bg": "#202226",
}

_theme_name: str = "light"


def resolve(theme_setting: str) -> str:
    """Resolve a preferência do usuário ('system'/'light'/'dark') em light|dark."""
    if theme_setting in {"light", "dark"}:
        return theme_setting
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None and app.styleHints().colorScheme() == Qt.ColorScheme.Dark:
            return "dark"
    except Exception:
        pass
    return "light"


def set_theme(name: str) -> None:
    global _theme_name
    _theme_name = "dark" if name == "dark" else "light"


def current() -> str:
    return _theme_name


def is_dark() -> bool:
    return _theme_name == "dark"


def tokens(name: str | None = None) -> dict[str, str]:
    return DARK if (name or _theme_name) == "dark" else LIGHT


def tok(key: str, name: str | None = None) -> str:
    return tokens(name).get(key, "#000000")


# ---------------------------------------------------------------------------
# Helpers de estilo usados em tempo de execução (setStyleSheet pontual)
# ---------------------------------------------------------------------------

_STATUS_COLORS = {
    "ok": "ok",
    "warn": "warn",
    "danger": "danger",
    "info": "info",
    "neutral": "text_muted",
    "text": "text",
}


def status(kind: str) -> str:
    """Estilo inline para rótulos de status dinâmicos (ok/warn/danger/...)."""
    key = _STATUS_COLORS.get(kind, "text")
    return f"color: {tok(key)}; font-weight: 600;"


_BADGES = {
    "operational": ("ok", "ok_bg"),
    "stopped": ("neutral", "neutral_bg"),
    "missing": ("warn", "warn_bg"),
    "not_configured": ("neutral", "neutral_bg"),
    "attention": ("warn", "warn_bg"),
    "error": ("danger", "danger_bg"),
}


def badge(state: str) -> tuple[str, str]:
    """Retorna (fundo, texto) do badge de estado do módulo."""
    fg_key, bg_key = _BADGES.get(state, ("neutral", "neutral_bg"))
    return tok(bg_key), tok(fg_key)


def alert_color(level: str) -> str:
    return tok({"error": "danger", "warning": "warn", "info": "info"}.get(level, "text_muted"))


# ---------------------------------------------------------------------------
# Paleta Qt (fundo/base/selecação) — usa os mesmos tokens
# ---------------------------------------------------------------------------

def build_palette(name: str | None = None) -> QPalette:
    t = tokens(name)
    p = QPalette()
    p.setColor(QPalette.Window, QColor(t["bg"]))
    p.setColor(QPalette.WindowText, QColor(t["text"]))
    p.setColor(QPalette.Base, QColor(t["surface"]))
    p.setColor(QPalette.AlternateBase, QColor(t["surface_alt"]))
    p.setColor(QPalette.ToolTipBase, QColor(t["surface"]))
    p.setColor(QPalette.ToolTipText, QColor(t["text"]))
    p.setColor(QPalette.Text, QColor(t["text"]))
    p.setColor(QPalette.Button, QColor(t["surface"]))
    p.setColor(QPalette.ButtonText, QColor(t["text"]))
    p.setColor(QPalette.BrightText, QColor("#ffffff"))
    p.setColor(QPalette.Highlight, QColor(t["accent"]))
    p.setColor(QPalette.HighlightedText, QColor(t["on_accent"]))
    p.setColor(QPalette.PlaceholderText, QColor(t["text_faint"]))
    p.setColor(QPalette.Link, QColor(t["accent"]))
    p.setColor(QPalette.Shadow, QColor("#000000"))
    return p


# ---------------------------------------------------------------------------
# Stylesheet global
# ---------------------------------------------------------------------------

_QSS = Template("""/* ===== Base ===== */
QMainWindow { background: $bg; }
QWidget { color: $text; font-size: 13px; }
QLabel { color: $text; background: transparent; }

/* ===== Tipografia / hierarquia ===== */
QLabel#pageTitle { font-size: 26px; font-weight: 700; color: $text; }
QLabel#cardTitle { font-size: 15px; font-weight: 700; color: $text; }
QLabel#itemTitle { font-size: 13px; font-weight: 600; color: $text; }
QLabel#muted { color: $text_muted; font-size: 13px; }
QLabel#brand { font-size: 22px; font-weight: 800; color: $text; }
QLabel#brandSub { color: $text_muted; font-size: 12px; }
QLabel#hint { color: $text_muted; font-size: 13px; }

/* ===== Superfícies ===== */
QFrame#card { background: $surface; border: 1px solid $border; border-radius: 12px; }

/* ===== Sidebar ===== */
QFrame#sidebarFrame { background: $sidebar_bg; border-right: 1px solid $border; }
QListWidget#sidebar { background: transparent; border: none; outline: 0; padding: 2px; }
QListWidget#sidebar::item {
    padding: 9px 12px; margin: 1px 3px; border-radius: 8px;
    color: $text_muted; font-size: 13px;
}
QListWidget#sidebar::item:hover { background: $sidebar_hover; color: $text; }
QListWidget#sidebar::item:selected {
    background: $selection_bg; color: $selection_fg; font-weight: 600;
}

/* ===== Botões ===== */
QPushButton {
    background: $accent; color: $on_accent;
    border: 1px solid transparent; border-radius: 8px;
    padding: 8px 16px; font-weight: 600; font-size: 13px;
}
QPushButton:hover { background: $accent_hover; }
QPushButton:pressed { background: $accent_pressed; }
QPushButton:focus { border-color: $focus; }
QPushButton:disabled { background: $surface_alt; color: $text_faint; border-color: $border; }

QPushButton#secondary {
    background: $surface; color: $text;
    border: 1px solid $border_strong; font-weight: 500;
}
QPushButton#secondary:hover { background: $surface_alt; border-color: $text_faint; }
QPushButton#secondary:pressed { background: $border; }
QPushButton#secondary:focus { border-color: $accent; }
QPushButton#secondary:disabled { background: $surface_alt; color: $text_faint; border-color: $border; }

QPushButton#danger { background: $danger_solid; color: #ffffff; }
QPushButton#danger:hover { background: #991b1b; }
QPushButton#danger:disabled { background: $surface_alt; color: $text_faint; border-color: $border; }

/* ===== Campos de formulário ===== */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: $surface; color: $text;
    border: 1px solid $border_strong; border-radius: 8px;
    padding: 7px 10px; min-height: 18px;
    selection-background-color: $selection_bg; selection-color: $selection_fg;
}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover { border-color: $text_faint; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: $accent; }
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {
    background: $surface_alt; color: $text_faint; border-color: $border;
}
QLineEdit[readOnly="true"] { background: $surface_alt; color: $text_muted; }
QComboBox { padding-right: 10px; }
QComboBox QAbstractItemView {
    background: $surface; color: $text;
    border: 1px solid $border_strong; border-radius: 8px;
    padding: 2px; outline: 0;
    selection-background-color: $selection_bg; selection-color: $selection_fg;
}

/* ===== Listas ===== */
QListWidget, QListView {
    background: $surface; color: $text;
    border: 1px solid $border; border-radius: 10px;
    padding: 4px; outline: 0;
}
QListWidget::item, QListView::item {
    padding: 7px 8px; border-radius: 6px; color: $text;
}
QListWidget::item:hover, QListView::item:hover { background: $sidebar_hover; }
QListWidget::item:selected, QListView::item:selected {
    background: $selection_bg; color: $selection_fg;
}

/* ===== Saída / prévia de configuração ===== */
QTextBrowser {
    background: $code_bg; color: $text;
    border: 1px solid $border; border-radius: 10px;
    padding: 10px;
}
QTextBrowser#output { font-family: "DejaVu Sans Mono"; font-size: 12px; }

/* ===== Formulários auxiliares ===== */
QCheckBox, QRadioButton { color: $text; spacing: 7px; background: transparent; }
QCheckBox:disabled, QRadioButton:disabled { color: $text_faint; }
QCheckBox:focus, QRadioButton:focus { color: $text; }
QLabel:disabled { color: $text_faint; }

/* ===== Scrollbars ===== */
QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 11px; margin: 3px 2px; }
QScrollBar::handle:vertical { background: $border_strong; border-radius: 5px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: $text_faint; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0; width: 0; background: transparent; border: none;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 11px; margin: 2px 3px; }
QScrollBar::handle:horizontal { background: $border_strong; border-radius: 5px; min-width: 32px; }
QScrollBar::handle:horizontal:hover { background: $text_faint; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    height: 0; width: 0; background: transparent; border: none;
}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }

/* ===== Diálogos / tooltips ===== */
QToolTip {
    background: $surface; color: $text;
    border: 1px solid $border_strong; border-radius: 6px;
    padding: 6px 8px; font-size: 12px;
}
QMessageBox, QDialog { background: $surface; }
QMessageBox QLabel, QDialog QLabel { color: $text; background: transparent; }
QMessageBox QPushButton, QDialog QPushButton { min-width: 90px; }
""")


def stylesheet(name: str | None = None) -> str:
    return _QSS.substitute(tokens(name))
