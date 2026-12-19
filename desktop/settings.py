"""Desktop preferences and completed model exports"""

import json
import re
from pathlib import Path

from PySide6.QtCore import QSettings

from app_runtime import application_directory


class DesktopSettings:
    def __init__(self):
        self._store = QSettings("R6ForgeExtractor", "Desktop")

    def game_directory(self):
        try:
            from config import GAME_DIR
            default = str(GAME_DIR)
        except ImportError:
            default = ""
        return self._store.value("game_directory", default, type=str)

    def set_game_directory(self, text):
        self._store.setValue("game_directory", text.strip())

    def blender_executable(self, default):
        return self._store.value("blender_executable", str(default), type=str)

    def set_blender_executable(self, text):
        self._store.setValue("blender_executable", text.strip())

    def model_export_directory(self):
        default = application_directory() / "output"
        return self._store.value("export_directory", str(default), type=str)

    def set_model_export_directory(self, folder):
        self._store.setValue("export_directory", str(folder))

    def audio_export_directory(self):
        return self._store.value("audio_export_directory", "", type=str)

    def set_audio_export_directory(self, folder):
        self._store.setValue("audio_export_directory", str(folder))

    @staticmethod
    def _export_key(uid):
        return f"exports/{uid:016X}"

    def _read_export(self, key):
        try:
            values = json.loads(self._store.value(key, "", type=str))
        except (TypeError, ValueError):
            return ()

        if not isinstance(values, list) or not values:
            return ()

        models = []
        for value in values:
            if not isinstance(value, str) or "\0" in value:
                return ()
            path = Path(value)
            if not path.is_absolute() or path.suffix.lower() != ".gltf":
                return ()
            models.append(path)
        return tuple(models)

    def completed_export(self, uid):
        return self._read_export(self._export_key(uid))

    def clear_completed_export(self, uid):
        self._store.remove(self._export_key(uid))
        self._store.sync()

    def save_completed_export(self, uid, models):
        paths = [str(path.resolve()) for path in models]
        self._store.setValue(self._export_key(uid), json.dumps(paths))
        self._store.sync()

    def protected_models(self):
        return [
            path
            for key in self._store.allKeys()
            if re.fullmatch(r"exports/[0-9A-Fa-f]{16}", key)
            for path in self._read_export(key)
        ]