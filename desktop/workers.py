"""Background registry loading and preview cache cleanup for the desktop app"""

from PySide6.QtCore import QThread, Signal

from desktop.preview_cache import clean_preview_cache
from src.elite_skins import elite_outfits
from src.operator_registry import default_operators, load_registry_snapshot

class RegistryLoader(QThread):
    """Load defaults and Elite outfits from a single registry snapshot"""

    loaded = Signal(object, object, str)
    failed = Signal(object)

    def __init__(self, archive, parent=None):
        super().__init__(parent)
        self.archive = archive

    def run(self):
        try:
            snapshot = load_registry_snapshot(self.archive)
            operators = default_operators(snapshot)
            try:
                outfits = elite_outfits(snapshot)
            except (OSError, ValueError) as error:
                self.loaded.emit(operators, (), f"Elite outfits unavailable: {error}")
            else:
                self.loaded.emit(operators, outfits, "")
        except Exception as error:
            self.failed.emit(f"{type(error).__name__}: {error}")

class CacheCleaner(QThread):
    """Count or remove eligible previews and report the result to the window"""

    def __init__(self, options, parent=None):
        super().__init__(parent)
        self.options = options
        self.result = None

    def run(self):
        try:
            self.result = clean_preview_cache(**self.options)
        except Exception as error:
            self.result = {
                "count": 0,
                "bytes": 0,
                "skipped": 0,
                "errors": [str(error)],
            }