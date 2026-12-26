"""Local web viewer for prepared R6 model data"""

import json
import mimetypes
import threading
import uuid
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from html import escape

from PySide6.QtCore import QUrl, QTimer, QObject, Signal, Slot, QFile, QIODevice
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel
from PySide6.QtGui import QColor
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebChannel import QWebChannel

from app_runtime import resource_directory
from desktop.preview_cache import CacheLease, read_preview_manifest

class MaterialBridge(QObject):
    material_selected = Signal(str)

    @Slot(str)
    def showMaterial(self, text):
        self.material_selected.emit(text)

class PreviewWidget(QWidget):
    def __init__(self, parent=None, *, focus=False):
        super().__init__(parent)
        self.focus = focus
        self.viewer_root = resource_directory() / "viewer"
        self.model_root = None
        self.cache_lease = None
        self.manifest = None
        self.token = uuid.uuid4().hex

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel("Select an operator and click Load Preview.")
        self.view = QWebEngineView()
        self.material_bridge = MaterialBridge(self)
        self.web_channel = QWebChannel(self.view.page())
        self.web_channel.registerObject("materialBridge", self.material_bridge)
        self.view.page().setWebChannel(self.web_channel)
        self.view.page().setBackgroundColor("#19191b")
        self.view.setStyleSheet("background-color: #19191b;")
        self.state_css = (self.viewer_root / "states.css").read_text(encoding="utf-8")
        self.show_welcome()
        layout.addWidget(self.label)
        layout.addWidget(self.view, 1)

        script = QFile(":/qtwebchannel/qwebchannel.js")
        if not script.open(QIODevice.OpenModeFlag.ReadOnly):
            raise RuntimeError("Cannot read Qt WebChannel JavaScript resource")
        try:
            self.web_channel_script = bytes(script.readAll())
        finally:
            script.close()

        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                path = unquote(urlsplit(self.path).path)
                prefix = f"/{owner.token}/"
                if not path.startswith(prefix):
                    self.send_error(404)
                    return

                relative = path[len(prefix):]
                try:
                    if relative == "manifest.json":
                        if owner.manifest is None:
                            self.send_error(404)
                            return
                        payload = json.dumps(owner.manifest).encode("utf-8")
                        content_type = "application/json"
                    elif relative == "viewer/qwebchannel.js":
                        payload = owner.web_channel_script
                        content_type = "text/javascript"
                    else:
                        category, separator, filename = relative.partition("/")
                        roots = {
                            "viewer": owner.viewer_root,
                            "model": owner.model_root
                        }
                        root = roots.get(category)
                        if not separator or root is None:
                            self.send_error(404)
                            return

                        root = root.resolve()
                        target = (root / filename).resolve()
                        if not target.is_relative_to(root) or not target.is_file():
                            self.send_error(404)
                            return

                        payload = target.read_bytes()
                        content_type = "text/javascript" if target.suffix == ".js" else mimetypes.guess_type(target.name)[0] or "application/octet-stream"

                    self.send_response(200)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(payload)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(payload)
                except OSError:
                    self.send_error(404)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

        self.observed_signature = self.viewer_signature()
        self.loaded_signature = self.observed_signature
        self.viewer_changed_at = time.monotonic()
        self.reload_check_pending = False

        self.reload_timer = QTimer(self)
        self.reload_timer.setInterval(500)
        self.reload_timer.timeout.connect(self.check_viewer_changes)
        if not getattr(sys, "frozen", False):
            self.reload_timer.start()

    def show_welcome(self):
        self.show_state("Model Preview", "Choose Load Operators to browse the roster or open Environment to explore Props and shared Gadgets.")

    def _release_preview(self):
        self.manifest = None
        self.model_root = None

        if self.cache_lease is not None:
            self.cache_lease.close()
            self.cache_lease = None

    def show_state(self, title, message, *, state="idle"):
        self._release_preview()
        self.setAutoFillBackground(False)
        self.preparing = state == "loading"
        self.label.hide()

        hints = ""

        if state == "idle":
            hints = """
                <footer>
                    <kbb>F</kbd> Fit model &nbsp;
                    <kbd>Shift + Click</kbd> Inspect material
                </footer>
            """

        self.view.setHtml(f"""
            <!doctype html>
            <html lang="en">
                <head>
                    <meta charset="utf-8">
                    <style>{self.state_css}</style>
                </head>
                <body>
                    <main id="status" data-state="{escape(state)}" role="status">
                        <h1>{escape(str(title))}</h1>
                        <p>{escape(str(message))}</p>
                        {hints}
                    </main>
                </body>
            </html>
        """)

    def show_loading(self, name):
        self.show_state(f"Preparing {name}", "Checking the Preview Cache and preparing the Model Files.", state="loading")

    def show_failure(self, message):
        self.show_state("Could not prepare Preview", f"{message}\nUse Load Preview to try again.", state="error")
    
    def load_manifest(self, path):
        lease = CacheLease(Path(path).resolve().parent)
        try:
            self._load_manifest(path)
        except Exception:
            lease.close()
            raise

        previous = self.cache_lease
        self.cache_lease = lease
        if previous is not None:
            previous.close()

    def _load_manifest(self, path):
        path = Path(path).resolve()
        document = read_preview_manifest(path, check_resources=False)
        root = path.parent
        models = [
            f"/{self.token}/model/{quote(relative, safe='/')}"
            for relative in document["models"]
        ]

        self.model_root = root
        self.manifest = {
            "name": document["operator_name"],
            "focus": self.focus,
            "models": models
        }
        if not self.focus:
            self.label.setText(f"{document['operator_name']} - basic glTF material preview")
            self.label.show()

        if self.focus:
            palette = self.palette()
            palette.setColor(self.backgroundRole(), QColor("#bfbdba"))
            self.setPalette(palette)
            self.setAutoFillBackground(True)

        self.preparing = False
        port = self.server.server_address[1]
        self.view.load(QUrl(f"http://127.0.0.1:{port}/{self.token}/viewer/index.html"))

    def viewer_signature(self):
        return tuple(
            (path.name, path.stat().st_mtime_ns, path.stat().st_size)
            for path in sorted(self.viewer_root.iterdir())
            if path.is_file() and path.suffix in {".js", ".html", ".css"}
        )

    def check_viewer_changes(self):
        try:
            signature = self.viewer_signature()
        except OSError:
            return # An editor may briefly remove the file while saving

        if signature != self.observed_signature:
            self.observed_signature = signature
            self.viewer_changed_at = time.monotonic()
            return

        if signature == self.loaded_signature or time.monotonic() - self.viewer_changed_at < 1.0 or self.manifest is None or self.reload_check_pending:
            return

        self.reload_check_pending = True

        def finished(reloaded):
            self.reload_check_pending = False
            if reloaded:
                self.loaded_signature = signature

        self.view.page().runJavaScript(
            """
            (() => {
                const button = document.querySelector("#reload");
                if (!button || button.disabled || typeof button.onclick !== "function") {
                    return false;
                }

                button.click();
                return true;
            })()
            """,
            finished
        )

    def shutdown(self):
        self.server.shutdown()
        self.server.server_close()
        self._release_preview()