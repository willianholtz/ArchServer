from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from archserver.app import create_window
from archserver.core.settings import load_settings
from archserver.ui import theme


def apply_theme(app: QApplication, theme_setting: str) -> str:
    """Resolve e aplica o tema (paleta + stylesheet) a partir dos tokens."""
    resolved = theme.resolve(theme_setting)
    theme.set_theme(resolved)
    app.setStyle("Fusion")
    app.setPalette(theme.build_palette(resolved))
    app.setStyleSheet(theme.stylesheet(resolved))
    return resolved


def main() -> int:
    settings = load_settings()
    app = QApplication(sys.argv)
    app.setApplicationName("ArchServer")
    app.setOrganizationName("ArchServer")
    apply_theme(app, settings.theme)
    window = create_window()
    if settings.start_maximized:
        window.showMaximized()
    else:
        window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
