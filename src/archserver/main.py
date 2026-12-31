from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from archserver.app import create_window


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("ArchServer")
    app.setOrganizationName("ArchServer")
    window = create_window()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
