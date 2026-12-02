import sys
from PySide6.QtWidgets import QApplication
from src.db import db_manager


def main():
    app = QApplication(sys.argv)
    db_manager.init_db()

    # Create and show your main window here
    # window = MainWindow()
    # window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()