"""Search, preview and export the installed audio library"""

import json
import re
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QProcess, QTemporaryDir, QTimer, Qt, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QTableView, QPushButton,
    QSlider, QVBoxLayout, QWidget
)

from app_runtime import application_directory
from desktop.audio_table import AudioTable
from desktop.processes import WorkerProcess
from desktop.theme import action_icon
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

        self.scope = QComboBox()
        self.scope.addItems(["All sounds", "With labels", "Unnamed"])

        self.archive = QPushButton("Extract from archive...")
        self.archive.setFlat(True)

        self.model = AudioTable(self)

        self.list = QTableView()
        self.list.setModel(self.model)
        self.list.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.list.setWordWrap(False)
        self.list.setShowGrid(False)
        self.list.verticalHeader().hide()
        self.list.verticalHeader().setDefaultSectionSize(32)

        header = self.list.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setHighlightSections(False)

        self.list.setColumnWidth(1, 268)
        self.list.setColumnWidth(2, 192)
        self.list.setColumnWidth(3, 104)

        self.list.setStyleSheet("""
            QTableView {
                background: #19191b;
                border: none;
                selection-background-color: #45351e;
                selection-color: #ffca73;
            }

            QHeaderView::section {
                background: #262628;
                color: #c1c1c5;
                border: none;
                padding: 8px;
                font-weight: 600;
            }

            QTableView::item {
                padding: 0 6px;
            }

            QTableView::item:hover:!selected {
                background: #242426;
            }
        """)

        self.count = QLabel()
        self.count.setObjectName("inspectorHint")

        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)

        self.play = QPushButton("Play")
        self.play.setMinimumWidth(76)
        self.stop = QPushButton("Stop")

        self.seek = QSlider(Qt.Orientation.Horizontal)
        self.seek.setRange(0, 0)

        self.clock = QLabel("0:00 / 0:00")
        self.clock.setStyleSheet("font: 10pt Consolas;")

        self.format = QComboBox()
        self.format.addItems(["WAV", "WEM"])

        self.export = QPushButton(action_icon("export", "#211909"), "Export selected")
        self.export.setObjectName("primaryAction")

        filters = QHBoxLayout()
        filters.addWidget(self.search, 1)
        filters.addWidget(self.scope)
        filters.addWidget(self.archive)

        controls = QHBoxLayout()
        for widget in (self.play, self.stop, self.seek, self.clock, self.format, self.export):
            controls.addWidget(widget)

        info = QHBoxLayout()
        info.addWidget(self.count)

        self.status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        info.addWidget(self.status, 1)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addLayout(filters)
        layout.addWidget(self.list, 1)
        layout.addLayout(info)
        layout.addLayout(controls)

        self.search.textChanged.connect(self.filter_sounds)
        self.scope.currentIndexChanged.connect(self.filter_sounds)
        self.stop.clicked.connect(self.player.stop)
        self.list.doubleClicked.connect(self.listen)
        self.play.clicked.connect(self.listen)
        self.export.clicked.connect(self.export_selected)
        self.seek.sliderMoved.connect(self.player.setPosition)
        self.player.durationChanged.connect(self.update_time)
        self.player.positionChanged.connect(self.update_time)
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

    def filter_sounds(self):
        self.model.filter(self.search.text(), self.scope.currentIndex())
        self.update_buttons()

    def update_time(self):
        def stamp(ms):
            minutes, seconds = divmod(max(0, ms) // 1000, 60)
            return f"{minutes}:{seconds:02d}"

        position = self.player.position()
        duration = self.player.duration()

        self.seek.setMaximum(duration)

        if not self.seek.isSliderDown():
            self.seek.setValue(position)

        self.clock.setText(f"{stamp(position)} / {stamp(duration)}")

    def update_buttons(self, *_):
        current = self.model.source_row(self.list.currentIndex())
        selection = self.list.selectionModel()
        selected = sum(block.height() for block in selection.selection())
        total = self.model.rowCount()

        unit = "sound" if total == 1 else "sounds"
        self.count.setText(f"{total:,} {unit}  /  {selected:,} selected")

        state = self.player.playbackState()
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        idle = self.job is None

        self.play.setText("Pause" if playing and current == self.loaded_row else "Play")
        self.play.setEnabled(idle and current >= 0 and selection.isSelected(self.list.currentIndex()))
        self.stop.setEnabled(state != QMediaPlayer.PlaybackState.StoppedState)
        self.export.setEnabled(idle and selected > 0)
        self.format.setEnabled(idle)
        self.archive.setEnabled(idle)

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
        self.model.set_catalog([])
        self.update_buttons()
        if not archives or not (game / game_paths.REGISTRY_ARCHIVE).is_file():
            self.status.setText("Choose the Siege installation folder in Settings.")
            return

        try:
            saved, _, rows = json.loads(self.cache.read_text(encoding="utf-8"))
            if saved != signature or not isinstance(rows, list):
                raise ValueError("Invalid or outdated audio catalog")

            names = {path.name for path in archives}
            for row in rows:
                if not isinstance(row, list) or len(row) != 4:
                    raise ValueError("Invalid audio row")
                archive, key, size, label = row
                if not isinstance(archive, str) or archive not in names or not isinstance(key, str) or not re.fullmatch(r"[0-9A-Fa-f]{16}(?:_[0-9A-Fa-f]{1,16})?", key) or type(size) is not int or size < 12 or not isinstance(label, str):
                    raise ValueError("Invalid audio entry")
        except (OSError, ValueError, TypeError) as error:
            if indexed_signature == signature:
                self.status.setText(f"Cannot load the rebuilt audio catalog: {error}")
            else:
                self.start("index", self.cache, lambda: self.refresh(indexed_signature=signature))
            return

        self.signature, self.stamps, self.rows = signature, stamps, rows
        self.model.set_catalog(rows)
        self.filter_sounds()
        self.status.setText("Double-click a sound to listen.")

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
        index = self.model.source_row(self.list.currentIndex())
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
            current = self.model.source_row(self.list.currentIndex())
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
        selected = self.list.selectionModel().selectedRows()
        if self.job is not None or not selected:
            return

        rows = [self.rows[self.model.source_row(index)] for index in selected]
        folder = QFileDialog.getExistingDirectory(self, "Export selected sounds", self.settings.audio_export_directory())
        if folder:
            self.settings.set_audio_export_directory(folder)
            mode = self.format.currentText().lower()
            self.submit(mode, folder, rows, lambda: self.status.setText(
                f"Exported {len(rows)} {mode.upper()} file(s) to {folder}"
            ))
