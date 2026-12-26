"""Settings page shared by the desktop workspaces."""

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QTabWidget, QVBoxLayout, QWidget
)

from src import game_paths

class SettingsDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.validators = []
        self.setWindowTitle("Settings")
        self.setMinimumWidth(560)
        self.resize(640, 334)
        self.setStyleSheet("""
            QLabel#settingsTitle { font-size: 18px; font-weight: 600; }
            QLabel#settingsNote { color: #b8b8bf; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        self.tabs = QTabWidget()
        self.tabs.tabBar().setDrawBase(False)
        layout.addWidget(self.tabs, 1)

        footer = QHBoxLayout()
        note = QLabel("Path changes are saved automatically.")
        note.setObjectName("settingsNote")
        footer.addWidget(note)
        footer.addStretch()

        close = QPushButton("Done")
        close.setObjectName("primaryAction")
        close.setDefault(True)
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        layout.addLayout(footer)

    def showEvent(self, event):
        super().showEvent(event)
        for validate in self.validators:
            validate()

    def page(self, title, heading, hint):
        widget = QWidget()
        self.tabs.addTab(widget, title)

        column = QVBoxLayout(widget)
        column.setContentsMargins(4, 18, 4, 10)
        column.setSpacing(10)

        label = QLabel(heading)
        label.setObjectName("settingsTitle")
        column.addWidget(label)

        description = QLabel(hint)
        description.setObjectName("settingsNote")
        description.setWordWrap(True)
        column.addWidget(description)
        return column

    def path_row(self, column, value, save, browse, *, folder=False):
        edit = QLineEdit(str(value))
        edit.setCursorPosition(0)
        edit.textChanged.connect(save)

        button = QPushButton("Browse...")
        button.setAutoDefault(False)
        button.clicked.connect(browse)

        row = QHBoxLayout()
        row.addWidget(edit, 1)
        row.addWidget(button)
        column.addLayout(row)

        status = QLabel()
        column.addWidget(status)

        def validate():
            text = edit.text().strip()
            path = Path(text)

            if folder:
                path = path / game_paths.REGISTRY_ARCHIVE

            name = game_paths.REGISTRY_ARCHIVE if folder else "Blender executable"

            try:
                found = bool(text) and path.is_file()
                if not folder:
                    found = found and path.name.lower() == "blender.exe"
            except (OSError, ValueError):
                found = False

            status.setText(f"{name} found" if found else f"{name} not found")
            status.setStyleSheet("color: #89d3a6" if found else "color: #ffbf52")

        timer = QTimer(edit)
        timer.setSingleShot(True)
        timer.timeout.connect(validate)
        edit.textChanged.connect(lambda: timer.start(300))
        self.finished.connect(timer.stop)
        self.validators.append(validate)
        return edit, button

    def action(self, column, text, callback):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(self.accept)
        button.clicked.connect(callback)

        column.addStretch()
        column.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        return button