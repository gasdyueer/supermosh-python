"""Supermosh Python — datamosh video editor."""

import sys

from PySide6.QtWidgets import QApplication

from supermosh.gui.main_window import MainWindow


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("Supermosh Python")
    app.setOrganizationName("Supermosh")

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
