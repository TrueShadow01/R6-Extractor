"""Shared Qt style, palette and stylesheet for the desktop application"""

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

STYLE_NAME = "Fusion"

def _build_palette() -> QPalette:
    palette = QPalette()
    role = QPalette.ColorRole
    colors = {
        role.Window: "#181c22",
        role.WindowText: "#e8edf4",
        role.Base: "#202630",
        role.AlternateBase: "#262e39",
        role.Text: "#e8edf4",
        role.Button: "#29323e",
        role.ButtonText: "#e8edf4",
        role.Highlight: "#42c8bd",
        role.HighlightedText: "#102320",
        role.ToolTipBase: "#29323e",
        role.ToolTipText: "#e8edf4",
        role.PlaceholderText: "#94a3b8",
        role.Link: "#42c8bd",
    }
    for key, color in colors.items():
        palette.setColor(key, QColor(color))

    for key in (role.Text, role.WindowText, role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, key, QColor("#798596"))

    return palette

def apply_modern_theme(app: QApplication) -> None:
    app.setFont(QFont("Segoe UI", 10))
    app.setPalette(_build_palette())
    app.setStyleSheet("""
            QWidget {
                font-family: "Segoe UI";
                font-size: 10pt;
            }
            QPlainTextEdit#activityLog {
                font-family: "Consolas";
                font-size: 9pt;
            }
            QPushButton {
                padding: 7px 12px;
                border: 1px solid #3b4656;
                border-radius: 6px;
                background: palette(button);
                color: palette(button-text);
            }
            QPushButton:hover {
                background: #354152;
            }
            QPushButton:pressed {
                background: #1c2530;
            }
            QPushButton:checked {
                background: #223e40;
                border-color: #42c8bd;
            }
            QPushButton:focus {
                border-color: #42c8bd;
            }
    
            QPushButton#primaryAction {
                background: #42c8bd;
                color: #102320;
                border-color: #42c8bd;
                font-weight: 600;
            }
            QPushButton#primaryAction:hover {
                background: #69d8cf;
            }
            QPushButton#primaryAction:pressed {
                background: #2ca79e;
            }
            QPushButton#primaryAction:focus {
                border-color: #e8edf4;
            }
    
            QPushButton:disabled, QPushButton#primaryAction:disabled {
                background: #242b35;
                color: #798596;
                border-color: #303947;
            }
    
            QLineEdit, QPlainTextEdit, QListWidget {
                background: palette(base);
                color: palette(text);
                border: 1px solid #354050;
                border-radius: 6px;
                padding: 6px;
                selection-background-color: palette(highlight);
                selection-color: palette(highlighted-text);
            }
            QLineEdit:focus, QPlainTextEdit:focus, QListWidget:focus {
                border-color: #42c8bd;
            }
            QListWidget::item {
                padding: 6px;
                border-radius: 4px;
            }
            QListWidget::item:hover {
                background: #2b3745;
            }
            QListWidget::item:selected {
                background: #42c8bd;
                color: #102320;
            }
    
            QTabWidget::pane {
                border: 1px solid #354050;
                border-radius: 6px;
            }
            QTabBar::tab {
                padding: 8px 12px;
                margin-right: 3px;
                background: #242c37;
                color: #aab7c8;
            }
            QTabBar::tab:selected {
                background: #334252;
                color: #e8edf4;
            }
            QTabBar::tab:focus {
                border: 1px solid #42c8bd;
            }
    
            QLabel#inspectorHeading {
                color: #e8edf4;
                font-weight: 600;
                padding-top: 4px;
            }
            QLabel#inspectorHint {
                color: #94e3b8;
            }
            QComboBox#inspectorLayers {
                background: #29323e;
                color: #e8edf4;
                border: 1px solid #3b4656;
                border-radius: 6px;
                padding: 7px 10px;
                min-height: 20px;
            }
            QComboBox#inspectorLayers:hover, QComboBox#inspectorLayers:focus {
                border-color: #42c8bd;
            }
            QComboBox#inspectorLayers:disabled {
                background: #242b35;
                color: #798596;
                border-color: #303947;
            }
            QComboBox#inspectorLayers QAbstractItemView {
                background: #202630;
                color: #e8edf4;
                border: 1px solid #3b4656;
                selection-background-color: #42c8bd;
                selection-color: #102320;
                padding: 4px;
            }
            QListWidget#textureCards::item {
                background: #262e39;
                border: 1px solid #354050;
                border-radius: 6px;
                padding: 8px;
            }
            QListWidget#textureCards::item:hover {
                background: #2b3745;
            }
            QListWidget#textureCards::item:selected {
                background: #223e40;
                border-color: #42c8bd;
                color: #e8edf4;
            }
    
            QCheckBox {
                spacing: 8px;
                padding: 3px;
            }
            QSplitter::handle {
                background: #181c22;
            }
            QSplitter::handle:hover {
                background: #42c8bd;
            }
            QStatusBar {
                border-top: 1px solid #303947;
            }
            QStatusBar::item  {
                border: none;
            }
        """)
