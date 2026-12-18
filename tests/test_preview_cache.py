"""Regression checks for cached model files."""

import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory


@unittest.skipUnless(find_spec("PySide6"), "Requires the desktop dependencies")
class PreviewCacheTests(unittest.TestCase):
    def test_incomplete_preview_is_not_reused(self):
        from desktop.preview_cache import model_files_exist

        with TemporaryDirectory() as folder:
            model = Path(folder) / "preview.gltf"
            binary = model.with_suffix(".bin")
            binary.write_bytes(b"1234")
            model.write_text("{}", encoding="utf-8")
            self.assertFalse(model_files_exist(model))

            document = {
                "asset": {"version": "2.0"},
                "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
                "buffers": [{"uri": binary.name, "byteLength": 4}],
            }
            model.write_text(json.dumps(document), encoding="utf-8")
            self.assertTrue(model_files_exist(model))

            binary.write_bytes(b"12")
            self.assertFalse(model_files_exist(model))