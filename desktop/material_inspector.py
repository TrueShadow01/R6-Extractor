"""Selected material details and cached texture thumbnails"""

import json
from pathlib import Path
from urllib.parse import unquote

from PySide6.QtCore import QSize, Qt, QSignalBlocker
from PySide6.QtGui import QIcon, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QPlainTextEdit, QPushButton, QTabWidget,
    QVBoxLayout, QWidget
)

from desktop.theme import action_icon

class MaterialInspector(QWidget):
    def __init__(self, preview, parent=None):
        super().__init__(parent)
        self.preview = preview
        self.cached_root = None
        self.documents = []
        self.capture_id = None

        self.hint = QLabel()
        self.hint.setObjectName("inspectorHint")
        self.hint.setWordWrap(True)
        self.hint.setTextFormat(Qt.TextFormat.PlainText)

        self.panel = QWidget()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.addWidget(self.hint, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.panel, 1)

        column = QVBoxLayout(self.panel)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)

        header = QHBoxLayout()
        heading = QLabel("Surface layer")
        heading.setObjectName("inspectorHeading")
        header.addWidget(heading, 1)

        copy = QPushButton(action_icon("copy"), "Copy report")
        copy.setToolTip("Copy the full material report")
        copy.setFlat(True)
        copy.clicked.connect(self.copy_report)
        header.addWidget(copy)
        column.addLayout(header)

        self.layer_choices = QComboBox()
        self.layer_choices.setMinimumContentsLength(16)
        self.layer_choices.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.layer_choices.currentIndexChanged.connect(self.choose_layer)
        column.addWidget(self.layer_choices)

        self.summary = QLabel()
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.summary.setStyleSheet("background: #202022; border-radius: 6px; padding: 10px; font: 10pt Consolas;")
        column.addWidget(self.summary)

        self.notice = QLabel()
        self.notice.setObjectName("inspectorHint")
        column.addWidget(self.notice)

        self.textures = QListWidget()
        self.textures.setIconSize(QSize(64, 64))
        self.textures.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.textures.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.textures.setSpacing(3)
        self.textures.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)

        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setStyleSheet("font: 9pt Consolas;")

        self.tabs = QTabWidget()
        self.tabs.tabBar().setDrawBase(False)
        self.tabs.addTab(self.textures, "Textures")
        self.tabs.addTab(self.details, "Report")
        column.addWidget(self.tabs, 1)

        self.clear()

    def copy_report(self):
        QApplication.clipboard().setText(self.details.toPlainText())

    def choose_layer(self, index):
        if index < 0 or self.capture_id is None:
            return

        arguments = json.dumps([index, self.capture_id])
        self.preview.view.page().runJavaScript(f"window.selectInspectorLayer?.(...{arguments});")

    def clear(self):
        self.cached_root = None
        self.documents = []
        self.setPlainText("Shift-click a model surface to inspect its material.")

    def setPlainText(self, text):
        try:
            report = json.loads(text)
        except (ValueError, TypeError):
            report = None

        if not isinstance(report, dict):
            report = {}

        layers = report.get("layers", [])
        self.capture_id = report.get("captureId")

        with QSignalBlocker(self.layer_choices):
            self.layer_choices.clear()
            self.layer_choices.addItems(layers)
            self.layer_choices.setCurrentIndex(report.get("selected", -1))

        self.textures.clear()
        self.tabs.setTabText(0, "Textures")
        self.details.setPlainText(report.get("text", text))

        self.panel.setVisible(bool(layers))
        self.hint.setVisible(not layers)

        if not layers:
            self.hint.setText("No surface here. Shift-click the model to try again." if "layers" in report else text)
            return

        surface = report.get("surface")
        if not surface:
            self.summary.setText("Reload the preview.")
            self.notice.hide()
            self.tabs.setCurrentWidget(self.details)
            return

        mode = "Blend" if surface["transparent"] else "Opaque"
        if surface["cutoff"] > 0:
            mode = "Blend + clip" if surface["transparent"] else "Cutout"

        self.summary.setText(f"Shader  {surface['shader']}\nMode  {mode}\nOpacity factor  {surface['opacity']:.3g}")

        fallback = surface.get("fallback")
        note = fallback or surface.get("approximation")

        self.notice.setVisible(bool(note))
        self.notice.setText("Fallback in use" if fallback else "Approximate material")
        self.notice.setToolTip(str(note or ""))

        material_name = surface["name"]
        root = self.preview.model_root

        if not root or not material_name:
            self.textures.addItem("No cached material available.")
            return

        root = Path(root).resolve()

        try:
            if root != self.cached_root:
                self.documents = [
                    (path, json.loads(path.read_text(encoding="utf-8")))
                    for path in sorted(root.rglob("*.gltf"))
                ]
                self.cached_root = root

            for path, document in self.documents:
                for material in document.get("materials", []):
                    if material.get("name") == material_name:
                        self.show_textures(root, path, document, material)
                        return

            self.textures.addItem("No matching cached material found.")
        except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
            self.textures.addItem(f"Texture inspection failed: {error}")

    def show_textures(self, root, gltf_path, document, material):
        references = []

        def gltf_texture(role, info):
            if info is None:
                return
            texture = document["textures"][info["index"]]
            image = document["images"][texture["source"]]
            if image.get("uri"):
                references.append((role, image["uri"]))

        pbr = material.get("pbrMetallicRoughness", {})
        gltf_texture("Base Color", pbr.get("baseColorTexture"))
        gltf_texture("Normal", material.get("normalTexture"))
        gltf_texture("Metallic / Roughness", pbr.get("metallicRoughnessTexture"))
        gltf_texture("Emissive", material.get("emissiveTexture"))
        gltf_texture("Occlusion", material.get("occlusionTexture"))

        extras = material.get("extras", {})
        for role, key in (("Packed: R metalness, G gloss", "siegePackedMaterialTexture"), ("Clothing mask", "siegeMaskTexture")):
            if extras.get(key):
                references.append((role, extras[key]))

        for index, filename in enumerate(extras.get("siegeDetailNormalTextures", []), start=1):
            references.append((f"Detail normal {index}", filename))

        references.extend(extras.get("siegeShaderTextures", {}).items())

        if not references:
            self.textures.addItem("This material has no exported textures.")
            return

        unique = dict.fromkeys(references)
        self.tabs.setTabText(0, f"Textures ({len(unique)})")
        for role, uri in unique:
            path = (gltf_path.parent / unquote(uri)).resolve()
            item = QListWidgetItem(f"{role}\n{Path(unquote(uri)).name}")
            self.textures.addItem(item)

            if not path.is_relative_to(root) or not path.is_file():
                item.setText(item.text() + "\nMissing or unsupported file")
                continue

            item.setToolTip(str(path))
            reader = QImageReader(str(path))
            size = reader.size()

            if size.isValid():
                item.setText(item.text() + f"\n{size.width()} x {size.height()}")
                scale = min(128 / size.width(), 128 / size.height(), 1.0)
                reader.setScaledSize(QSize(
                    max(1, round(size.width() * scale)),
                    max(1, round(size.height() * scale))
                ))

            image = reader.read()
            if image.isNull():
                item.setText(item.text() + "\nThumbnail unavailable")
            else:
                item.setIcon(QIcon(QPixmap.fromImage(image)))