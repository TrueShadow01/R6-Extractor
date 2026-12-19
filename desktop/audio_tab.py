"""Search, preview and export the installed audio library"""

import json
import re
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QProcess, QSortFilterProxyModel, QStringListModel, QTemporaryDir, QTimer, Qt, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout,
    QLabel, QLineEdit, QListView, QPushButton,
    QSlider, QVBoxLayout, QWidget
)

from app_runtime import application_directory
from desktop.processes import WorkerProcess
from src.audio_library import inventory
from src import game_paths

class AudioTab(QWidget):
    def __init__(self, game_edit, settings):
        super().__init__()
        self.game_edit = game_edit
        self.settings = settings
        self.cache = application_directory() / "output" / "audio-library.json"
        self.temp = QTemporaryDir()
        if not self.temp.isValid():
            raise OSError("Could not create an audio preview directory")
        self.folder = Path(self.temp.path())

        self.rows = []
        self.stamps = {}
        self.signature = None
        self.game = None
        self.job = None
        self.preview_path = None
        self.loaded_row = None

        self.player = QMediaPlayer(self)
        self.output = QAudioOutput(self)
        self.player.setAudioOutput(self.output)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search sounds, subtitles, IDs or archives...")
        self.search.setClearButtonEnabled(True)

        self.model = QStringListModel(self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)

        self.list = QListView()
        self.list.setModel(self.proxy)
        self.list.setUniformItemSizes(True)
        self.list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)

        self.play = QPushButton("Play")
        self.seek = QSlider(Qt.Orientation.Horizontal)
        self.seek.setRange(0, 0)
        self.format = QComboBox()
        self.format.addItems(["WAV", "WEM"])
        self.export = QPushButton("Export selected...")
        self.status = QLabel()
        self.status.setWordWrap(True)

        controls = QHBoxLayout()
        for widget in (self.play, self.seek, self.format, self.export):
            controls.addWidget(widget)
        layout = QVBoxLayout(self)
        layout.addWidget(self.search)
        layout.addWidget(self.list, 1)
        layout.addLayout(controls)
        layout.addWidget(self.status)

        self.search.textChanged.connect(self.proxy.setFilterFixedString)
        self.list.doubleClicked.connect(self.listen)
        self.play.clicked.connect(self.listen)
        self.export.clicked.connect(self.export_selected)
        self.seek.sliderMoved.connect(self.player.setPosition)
        self.player.durationChanged.connect(lambda value: self.seek.setRange(0, value))
        self.player.positionChanged.connect(self.seek.setValue)
        self.player.playbackStateChanged.connect(self.update_buttons)
        self.player.errorOccurred.connect(lambda _, message: self.status.setText(message))
        self.list.selectionModel().selectionChanged.connect(self.update_buttons)
        self.list.selectionModel().currentChanged.connect(self.update_buttons)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(350)
        self.timer.timeout.connect(self.refresh)
        game_edit.textChanged.connect(lambda: self.timer.start())
        self.update_buttons()

    def update_buttons(self, *_):
        current = self.proxy.mapToSource(self.list.currentIndex()).row()
        selected = self.list.selectionModel().hasSelection()
        playing = self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self.play.setText("Pause" if playing and current == self.loaded_row else "Play")
        self.play.setEnabled(self.job is None and selected and current >= 0)
        self.export.setEnabled(self.job is None and selected)

    def unload(self):
        self.player.stop()
        self.player.setSource(QUrl())
        self.loaded_row = None
        if self.preview_path:
            try:
                self.preview_path.unlink(missing_ok=True)
            except PermissionError:
                pass # Qt can hold the file still, QTemporaryDir cleans it up on exit
            self.preview_path = None

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self.refresh)

    def hideEvent(self, event):
        self.unload()
        super().hideEvent(event)

    def refresh(self, *, indexed_signature=None):
        if not self.isVisible() or self.job is not None:
            return

        game = Path(self.game_edit.text().strip()).resolve()
        archives, stamps, signature = inventory(game)
        if self.signature == signature:
            return

        self.unload()
        self.game = game
        self.signature = None
        self.rows = []
        self.stamps = {}
        self.model.setStringList([])
        if not archives or not (game / game_paths.REGISTRY_ARCHIVE).is_file():
            self.status.setText("Choose the Siege installation folder in Settings.")
            return

        try:
            saved, _, rows = json.loads(self.cache.read_text(encoding="utf-8"))
            if saved != signature or not isinstance(rows, list):
                raise ValueError("Invalid or outdated audio catalog")

            names = {path.name for path in archives}
            labels = []
            for row in rows:
                if not isinstance(row, list) or len(row) != 4:
                    raise ValueError("Invalid audio row")
                archive, key, size, label = row
                if not isinstance(archive, str) or archive not in names or not isinstance(key, str) or not re.fullmatch(r"[0-9A-Fa-f]{16}(?:_[0-9A-Fa-f]{1,16})?", key) or type(size) is not int or size < 12 or not isinstance(label, str):
                    raise ValueError("Invalid audio entry")
                labels.append(f"{label or 'Unnamed sound'} - {key} - {archive}")
        except (OSError, ValueError, TypeError) as error:
            if indexed_signature == signature:
                self.status.setText(f"Cannot load the rebuilt audio catalog: {error}")
            else:
                self.start("index", self.cache, lambda: self.refresh(indexed_signature=signature))
            return

        self.signature, self.stamps, self.rows = signature, stamps, rows
        self.model.setStringList(labels)
        self.status.setText(f"{len(rows):,} sounds. Double-click to listen.")

    def start(self, action, argument, on_success):
        process = WorkerProcess(self)
        self.job = process
        self.update_buttons()
        pending = ""

        def read(text):
            nonlocal pending
            lines = (pending + text).split("\n")
            pending = lines.pop()
            for line in reversed(lines):
                if line.strip():
                    self.status.setText(line.strip())
                    break

        def finish(ok):
            if self.job is not process:
                return
            if pending.strip():
                self.status.setText(pending.strip())
            self.job = None
            self.update_buttons()
            process.deleteLater()
            if ok:
                on_success()
            if self.window().property("closingAfterAudio"):
                self.window().close()
            elif self.game != Path(self.game_edit.text().strip()).resolve():
                self.refresh()

        def failed(message):
            self.status.setText(message)
            finish(False)

        process.text_ready.connect(read)
        process.start_failed.connect(failed)
        process.finished.connect(lambda code, status: finish(code == 0 and status == QProcess.ExitStatus.NormalExit))
        self.status.setText("Reading audio library..." if action == "index" else "Preparing audio...")
        process.start_worker("audio-library", [action, self.game, argument])

    def submit(self, mode, target, rows, done):
        request = self.folder / "selection.json"
        request.write_text(json.dumps({
            "mode": mode,
            "target": str(target),
            "rows": rows,
            "stamps": {row[0]: self.stamps[row[0]] for row in rows}
        }), encoding="utf-8")
        self.start("clips", request, done)

    def listen(self, *_):
        self.refresh()
        index = self.proxy.mapToSource(self.list.currentIndex()).row()
        if self.job is not None or not 0 <= index < len(self.rows):
            return

        if index == self.loaded_row:
            if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self.player.pause()
            else:
                self.player.play()
            return

        self.unload()
        path = self.folder / f"{uuid4().hex}.wav"
        row = self.rows[index]

        def ready():
            current = self.proxy.mapToSource(self.list.currentIndex()).row()
            if not self.isVisible() or current != index or self.game != Path(self.game_edit.text().strip()).resolve():
                path.unlink(missing_ok=True)
                return

            self.preview_path = path
            self.loaded_row = index
            self.player.setSource(QUrl.fromLocalFile(str(path)))
            self.player.play()
            self.status.setText(row[3] or row[1])

        self.submit("preview", path, [row], ready)

    def export_selected(self):
        self.refresh()
        selected = self.list.selectionModel().selectedIndexes()
        if self.job is not None or not selected:
            return

        rows = [self.rows[self.proxy.mapToSource(index).row()] for index in selected]
        folder = QFileDialog.getExistingDirectory(self, "Export selected sounds", self.settings.audio_export_directory())
        if folder:
            self.settings.set_audio_export_directory(folder)
            mode = self.format.currentText().lower()
            self.submit(mode, folder, rows, lambda: self.status.setText(
                f"Exported {len(rows)} {mode.upper()} file(s) to {folder}"
            ))
