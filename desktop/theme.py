"""Shared Qt style, palette and stylesheet for the desktop application"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

STYLE_NAME = "Fusion"

_ICONS = {
    "operators": (
        "M15 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2 "
        "M12.5 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 "
        "M16 3a4 4 0 0 1 0 8 M18 14q4 1 4 6"
    ),
    "preview": "M6 4L20 12 6 20Z",
    "export": "M12 3v12 M7 10l5 5 5-5 M4 15v5h16v-5",
    "open": "M13 4h7v7 M20 4L10 14 M9 5H4v15h15v-5",
    "options": (
        "M3 7h3m6 0h9 M3 17h9m6 0h3 "
        "M12 7a3 3 0 1 1-6 0 3 3 0 1 1 6 0 "
        "M18 17a3 3 0 1 1-6 0 3 3 0 1 1 6 0"
    ),
    "inspector": "M3 4h18v16H3Z M14 4v16",
    "settings": (
        "M9 2h6l1 3 3 1 2 4-2 2 2 2-2 4-3 1-1 3H9"
        "l-1-3-3-1-2-4 2-2-2-2 2-4 3-1Z "
        "M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0"
    ),
    "log": "M4 6l6 6-6 6 M12 18h8",
    "copy": "M9 9h12v12H9Z M15 5V3H3v12h2",
}


def action_icon(name: str, color: str = "#e4e4e7") -> QIcon:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path d="{_ICONS[name]}" fill="none" stroke="{color}" '
        'stroke-width="1.9" stroke-linecap="round" '
        'stroke-linejoin="round"/></svg>'
    )

    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.GlobalColor.transparent)

    with QPainter(pixmap) as painter:
        QSvgRenderer(svg.encode()).render(painter)

    pixmap.setDevicePixelRatio(3)

    return QIcon(pixmap)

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

        QPushButton, QTabBar#workspaceTabs::tab {
            font-size: 14px;
            font-weight: 600;
        }

        QFrame#focusDock QPushButton {
            padding: 8px 6px;
        }

        QPushButton:flat {
            background: transparent;
            color: #cdced2;
        }

        QPushButton:flat:hover {
            background: #29292c;
        }

        QPushButton:flat:checked {
            background: #45351e;
            color: #ffc361;
        }

        QPushButton:pressed, QPushButton:flat:pressed {
            background: #111113;
        }

        QPushButton#primaryAction:enabled:pressed {
            background: #e0982c;
        }

        QPushButton:disabled, QComboBox:disabled {
            color: #85858b;
            background: #212123;
        }

        QToolTip {
            color: #f4f4f3;
            background: #28282b;
            border: 1px solid #49494c;
            padding: 5px;
        }

        QCheckBox {
            padding: 4px;
            spacing: 8px;
        }
    """)
