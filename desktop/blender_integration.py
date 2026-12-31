"""Blender executable selection, add-on installation and model launch"""

import ctypes
import os
from pathlib import Path

from PySide6.QtCore import QProcess, QSignalBlocker
from PySide6.QtWidgets import QComboBox, QFileDialog, QMessageBox

from blender.install_addon import supported_blender_version

from app_runtime import external_program_environment, resource_directory
from desktop.preview_cache import model_files_exist
from src.environment import EnvironmentAsset
from src.gadgets import Gadget

def _blender_version(path):
    """Read Windows file metadata without launching the executable"""
    api = ctypes.windll.version
    size = api.GetFileVersionInfoSizeW(str(path), None)

    if not size:
        return None

    data = ctypes.create_string_buffer(size)
    info = ctypes.POINTER(ctypes.c_uint32)()
    length = ctypes.c_uint()

    if not api.GetFileVersionInfoW(str(path), 0, size, data):
        return None

    if not api.VerQueryValueW(data, "\\", ctypes.byref(info), ctypes.byref(length)):
        return None

    if not info or length.value < 52 or info[0] != 0xFEEF04BD:
        return None

    # VS_FIXEDFILEINFO stores the version in 2 32-bit fields
    version = info[2] >> 16, info[2] & 0xFFFF, info[3] >> 16

    return version if version[:2] == (4, 5) or version[0] == 5 else None

def detect_blenders(game_directory):
    """Find supported Blender installations in common Windows locations"""
    if os.name != "nt":
        return []

    roots = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    ]

    if os.environ.get("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "Programs")

    candidates = []

    for root in roots:
        try:
            candidates.extend((root / "Blender Foundation").glob("Blender */blender.exe"))
        except OSError:
            continue

    # Default Steam installation and the game's Steam Library
    steam = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam"
    candidates.append(steam / "steamapps/common/Blender/blender.exe")
    game = Path(game_directory.strip())

    if game.is_absolute() and game.parent.name.lower() == "common":
        candidates.append(game.parent / "Blender" / "blender.exe")

    found = {}

    for path in candidates:
        try:
            path = path.resolve(strict=True)

            if path not in found and path.is_file():
                version = _blender_version(path)
                if version:
                    found[path] = version
        except (OSError, ValueError, RuntimeError):
            continue

    # Prefer Blender 4.5, otherwise use the newest supported version
    return sorted(
        ((version, path) for path, version in found.items()),
        key=lambda item: (
            item[0][:2] == (4, 5),
            item[0],
            str(item[1])
        ),
        reverse=True
    )

class BlenderIntegration:
    def __init__(self, window):
        self.window = window
        self.last_models = ()

    def add_version_picker(self, dialog, column):
        w = self.window
        box = QComboBox()
        box.setAccessibleName("Detected Blender installations")
        box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        column.addWidget(box)

        def sync(text):
            path = Path(text.strip())
            index = next(
                (i for i in range(box.count()) if Path(box.itemData(i)) == path),
                -1
            )
            box.setCurrentIndex(index)
            box.setToolTip(text)

        def refresh():
            box.clear()
            installs = detect_blenders(w.game_path.text())

            for version, path in installs:
                label = ".".join(map(str, version))
                title = f"Blender {label}"

                if sum(v == version for v, _ in installs) > 1:
                    title += f"  ({path.parent})"

                box.addItem(title, str(path))

            box.setPlaceholderText("Choose a detected installation" if box.count() else "No installations found. Use Browse.")
            saved = w.settings.blender_executable("")

            with QSignalBlocker(edit):
                edit.setText(saved or box.itemData(0) or "")
                edit.setCursorPosition(0)
            sync(edit.text())

        def choose(index):
            path = box.itemData(index)

            if path:
                if edit.text() == path:
                    w.settings.set_blender_executable(path)
                else:
                    edit.setText(path)
                edit.setCursorPosition(0)

        dialog.validators.append(refresh)
        edit, browse = dialog.path_row(column, "", w.settings.set_blender_executable, self.choose_executable)

        box.activated.connect(choose)
        edit.textChanged.connect(sync)
        refresh()

        return box, edit, browse

    def choose_executable(self):
        w = self.window
        parent = w.blender_edit.window() if w.blender_edit.isVisible() else w
        filename, _ = QFileDialog.getOpenFileName(parent, "Choose Blender 4.5 or 5.x", w.blender_edit.text().strip(), "Blender executable (blender.exe)")
        if filename:
            w.blender_edit.setText(filename)
        return filename

    def _executable(self):
        value = self.window.blender_edit.text().strip()
        if not value or not Path(value).is_file():
            value = self.choose_executable()
            if not value:
                return None

        path = Path(value)
        if not path.is_file():
            self.window.report_error("Choose an existing Blender executable.")
            return None
        return path.resolve()

    def install_addon(self):
        w = self.window
        if w.worker is not None or w.export_process is not None:
            return

        blender = self._executable()
        if blender is None:
            return

        script = resource_directory() / "blender" / "install_addon.py"
        if not script.is_file():
            w.report_error(f"Installer not found: {script}")
            return

        def installed(code, status):
            if w.export_process is not process:
                return
            if status == QProcess.ExitStatus.NormalExit and code == 0:
                w.finish_export(True, "R6 add-on installed and enabled in Blender")
            else:
                w.finish_export(False, f"Blender installation failed (exit {code}), see log.")

        process = w.prepare_process(installed, script.parent)
        w.log.appendPlainText(f"Checking and installing into {blender}")
        w.statusBar().showMessage("Installing the R6 Blender add-on...")
        process.start_worker("install", [blender])

    def _save_destination(self, model):
        folder = model.parent.parent.parent
        filename, _ = QFileDialog.getSaveFileName(self.window, "Save portable Blender model", str(folder / f"{folder.name}.blend"), "Blender files (*.blend)", options=QFileDialog.Option.DontConfirmOverwrite)
        if not filename:
            return None
        if not filename.lower().endswith(".blend"):
            filename += ".blend"

        destination = Path(filename).expanduser().resolve()
        if destination.exists():
            if not destination.is_file():
                self.window.report_error("Choose a file, not a directory.")
                return None
            answer = QMessageBox.question(self.window, "Replace Blender File?", f"Replace the existing file?\n\n{destination}", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return None
        return destination

    def open_model(self):
        w = self.window
        if w.worker is not None or w.export_process is not None:
            return

        asset = w.selected_asset()
        if asset is None:
            w.report_error("Select a model first.")
            return

        models = w.settings.completed_export(asset.uid)
        if not models:
            w.report_error("Export the selected model successfully first.")
            return
        for model in models:
            if not model_files_exist(model):
                w.report_error(f"Missing or incomplete glTF: {model}\nExport the model again.")
                return

        blender = self._executable()
        if blender is None:
            return

        script = resource_directory() / "blender" / "open_operator.py"
        if not script.is_file():
            w.report_error(f"Launch script not found: {script}")
            return

        arguments = [
            "--factory-startup", "--addons", "io_scene_r6",
            "--python", str(script), "--",
        ]
        if isinstance(asset, (Gadget, EnvironmentAsset)):
            arguments.append("--gadget")
        elif w.ik_checkbox.isChecked():
            arguments.append("--experimental-ik")

        if w.portable_checkbox.isChecked():
            destination = self._save_destination(models[0])
            if destination is None:
                return
            arguments.extend(["--save-blend", str(destination)])

        arguments.extend(str(model) for model in models)
        self._check_and_launch(blender, script, arguments, models)

    def _check_and_launch(self, blender, script, arguments, models):
        w = self.window
        output = []

        def checked(code, status):
            if w.export_process is not process:
                return
            version = supported_blender_version("".join(output))
            if status != QProcess.ExitStatus.NormalExit or code != 0 or not version:
                w.finish_export(False, "Select Blender 4.5 or 5.x to open this model.")
                return

            try:
                with external_program_environment():
                    started, _ = QProcess.startDetached(str(blender), arguments, str(script.parent))
            except OSError as error:
                w.finish_export(False, f"Could not launch Blender: {error}")
                return

            if started:
                self.last_models = models
                w.finish_export(True, "Blender launched. Check the new window for the model.")
            else:
                w.finish_export(False, "Could not launch Blender.")

        process = w.prepare_process(checked, output=output.append)
        w.statusBar().showMessage("Checking Blender version...")
        try:
            with external_program_environment():
                process.start(str(blender), ["--version"])
        except OSError as error:
            w.finish_export(False, f"Could not check Blender version: {error}")