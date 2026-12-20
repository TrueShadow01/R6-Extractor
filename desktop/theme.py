"""Shared Qt style, palette and stylesheet for the desktop application"""

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

STYLE_NAME = "Fusion"

def apply_modern_theme(app: QApplication) -> None:
    app.setFont(QFont("Segoe UI", 10))

    palette = QPalette()
    role = QPalette.ColorRole

    for key, color in {
        role.Window: "#151516",
        role.Base: "#202022",
        role.AlternateBase: "#28282b",
        role.Button: "#29292c",
        role.Text: "#f4f4f3",
        role.WindowText: "#f4f4f3",
        role.ButtonText: "#f4f4f3",
        role.PlaceholderText: "#a5a5aa",
        role.Highlight: "#ffb949",
        role.HighlightedText: "#211909",
        role.Link: "#ffb949",
        role.ToolTipBase: "#242426",
        role.ToolTipText: "#ffffff",
    }.items():
        palette.setColor(key, QColor(color))

    for key in (role.Text, role.WindowText, role.ButtonText):
        palette.setColor(
            QPalette.ColorGroup.Disabled,
            key,
            QColor("#85858b")
        )

    app.setPalette(palette)

    app.setStyleSheet("""
        QLabel#focusBrand {
            font-size: 17px;
            font-weight: 600;
            padding: 0 10px;
        }

        QLabel#inspectorHeading {
            font-weight: 600;
        }

        QLabel#inspectorHint {
            color: #ffc96e;
        }

        QFrame#focusDock {
            background: #19191b;
            border-radius: 12px;
        }

        QPushButton, QComboBox, QLineEdit, QPlainTextEdit {
            background: #28282b;
            border: 1px solid transparent;
            border-radius: 6px;
            padding: 8px 10px;
        }

        QPlainTextEdit#activityLog {
            font: 9pt "Consolas";
        }

        QPushButton:hover, QComboBox:hover {
            background: #39393d;
        }

        QPushButton:checked, QListWidget::item:selected {
            background: #45351e;
            color: #ffc361;
        }

        QPushButton#primaryAction:enabled {
            background: #ffb949;
            color: #211909;
            font-weight: 600;
        }

        QPushButton#primaryAction:hover:enabled {
            background: #ffca73;
        }

        QPushButton:focus, QComboBox:focus, QLineEdit:focus {
            border-color: #ffb949;
        }

        QListWidget, QTabWidget::pane {
            background: #151516;
            border: none;
        }

        QListWidget::item {
            font-size: 14px;
            padding: 6px 10px;
            border-radius: 5px;
        }

        QListWidget::item:hover:!selected {
            background: #242426;
        }

        QTabBar::tab {
            padding: 10px 14px;
            color: #c1c1c5;
            border-bottom: 2px solid transparent;
        }

        QTabBar#teamFilter::tab {
            padding: 8px 5px;
        }

        QTabBar::tab:selected {
            border-color: #ffb949;
            color: #ffbf52;
        }

        QTabBar::tab:hover {
            background: #242426;
        }

        QSplitter::handle:hover {
            background: #ffb949;
        }

        QScrollBar:vertical {
            width: 7px;
            background: transparent;
        }

        QScrollBar::handle:vertical {
            min-height: 24px;
            border-radius: 3px;
            background: #515154;
        }

        QScrollBar::add-line:vertical,
        QScrollBar::sub-line:vertical {
            height: 0;
        }

        QStatusBar::item {
            border: none;
        }

        QCheckBox {
            padding: 4px;
            spacing: 8px;
        }
    """)
