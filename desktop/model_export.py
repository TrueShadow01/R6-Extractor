"""Run one model export and verify each glTF before recording success"""

from PySide6.QtCore import QProcess

from app_runtime import application_directory
from desktop.preview_cache import model_files_exist
from src import game_paths
from src.gadgets import Gadget, validate_gadget
from src.model import operator_model_jobs

class ModelExport:
    def __init__(self, window, asset, game):
        self.window = window
        self.asset = asset
        self.project = application_directory()
        archive = game / game_paths.MESH_ARCHIVE
        depgraph = game / game_paths.DEPGRAPH
        database = self.project / game_paths.ASSET_DATABASE

        for path in (archive, depgraph, database):
            if not path.is_file():
                raise FileNotFoundError(f"Required file not found: {path}")

        if isinstance(asset, Gadget):
            validate_gadget(game, asset)

        self.parts = operator_model_jobs(asset, database)
        if not self.parts:
            raise ValueError(f"No renderable models for {asset.name}")

        self.folder_name = "".join(
            "_" if char in '<>:"/\\|?*' or ord(char) < 32 else char
            for char in asset.name
        ).strip().rstrip(". ")
        if not self.folder_name:
            raise ValueError("Asset name cannot form an export folder.")

        self.arguments = [
            "model", str(archive),
            "--depgraph", str(depgraph),
            "--database", str(database)
        ]

    def start(self, folder):
        w = self.window
        self.directory = folder / self.folder_name
        self.models = tuple(
            self.directory / label / f"{uid:016X}" / f"{uid:016X}.gltf"
            for label, uid in self.parts
        )
        self.index = 0

        # A partial overwrite must not be offered as a completed export
        w.complete_exports.pop(self.asset.uid, None)
        w.settings.remove(f"exports/{self.asset.uid:016X}")
        w.settings.sync()

        w.log.appendPlainText(f"Exporting {self.asset.name} to {self.directory}")
        w.prepare_process(self._part_finished, self.project)
        self._start_part()

    def _start_part(self):
        label, uid = self.parts[self.index]
        destination = self.models[self.index].parent
        self.window.statusBar().showMessage(f"Exporting {self.index + 1}/{len(self.parts)}: {label} {uid:016X}")
        self.window.export_process.start_worker("cli", [*self.arguments, "--uid", f"{uid:016X}", "-o", destination])

    def _part_finished(self, exit_code, exit_status):
        w = self.window
        if w.model_export is not self:
            return

        if exit_status != QProcess.ExitStatus.NormalExit or exit_code != 0:
            w.finish_export(False, f"Exporter failed (exit {exit_code}), see log.")
            return

        model = self.models[self.index]
        if not model_files_exist(model):
            w.finish_export(False, f"Missing or incomplete glTF: {model}")
            return

        self.index += 1
        if self.index < len(self.parts):
            self._start_part()
            return

        w.complete_exports[self.asset.uid] = self.models
        w.save_completed_export(self.asset.uid, self.models)
        w.finish_export(True, f"Export complete: {self.directory}")
