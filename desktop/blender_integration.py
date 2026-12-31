"""Blender executable selection, add-on installation and model launch"""

from blender.install_addon import supported_blender_version
from pathlib import Path

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QFileDialog, QMessageBox

from app_runtime import external_program_environment, resource_directory
from desktop.preview_cache import model_files_exist
from src.environment import EnvironmentAsset
from src.gadgets import Gadget

DEFAULT_BLENDER = Path(r"C:\Program Files\Blender Foundation\Blender 4.5\blender.exe")

class BlenderIntegration:
    def __init__(self, window):
        self.window = window
        self.last_models = ()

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