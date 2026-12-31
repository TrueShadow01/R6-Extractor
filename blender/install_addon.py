"""Build and install the R6 add-on into the selected Blender version"""

import re
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from app_runtime import resource_directory, run_external

def supported_blender_version(output):
    match = re.search(r"^Blender ((?:4\.5|5\.\d+)\.\d+)\b", output, re.MULTILINE)
    return match.group(1) if match else None

def install(blender):
    blender = Path(blender).resolve()
    if not blender.is_file():
        raise FileNotFoundError(blender)

    version = run_external(
        [str(blender), "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=True,
    )

    detected = supported_blender_version(version.stdout)

    if not detected:
        raise RuntimeError("Select Blender 4.5 or 5.x.")

    print(f"Detected Blender {detected}", flush=True)

    addon = resource_directory() / "blender_addon" / "io_scene_r6"
    sources = {
        "io_scene_r6/__init__.py": addon / "__init__.py",
        "io_scene_r6/blender_preview.py": addon / "blender_preview.py",
        "io_scene_r6/blender_ik.py": addon / "blender_ik.py",
        "io_scene_r6/blender_glass.py": addon / "blender_glass.py"
    }
    for source in sources.values():
        if not source.is_file():
            raise FileNotFoundError(source)

    with tempfile.TemporaryDirectory(prefix="r6-addon-") as temporary:
        archive = Path(temporary) / "io_scene_r6.zip"
        with ZipFile(archive, "w",  ZIP_DEFLATED) as package:
            for destination, source in sources.items():
                package.write(source, destination)

        # Run inside Blender so the old add-on modules are unloaded before installation
        expression = f"""
import bpy
import addon_utils
import sys

if bpy.app.version[:2] != (4, 5) and bpy.app.version[0] != 5:
    raise RuntimeError("Blender 4.5 or 5.x is required")

module = "io_scene_r6"
addon_utils.disable(module, default_set=True)

for name in list(sys.modules):
    if name == module or name.startswith(module + "."):
        del sys.modules[name]

result = bpy.ops.preferences.addon_install(filepath={str(archive)!r}, overwrite=True)
if "FINISHED" not in result:
    raise RuntimeError("Add-on installation failed")

result = bpy.ops.preferences.addon_enable(module=module)
if "FINISHED" not in result or not addon_utils.check(module)[1]:
    raise RuntimeError("Add-on could not be enabled")

result = bpy.ops.wm.save_userpref()
if "FINISHED" not in result:
    raise RuntimeError("Could not save Blender preferences")

print("R6 add-on installed and enabled:", sys.modules[module].__file__)
"""
        print("Installing the current R6 add-on and material helper...", flush=True)
        run_external(
            [
                str(blender),
                "--background",
                "--python-exit-code", "1",
                "--python-expr", expression
            ],
            check=True
        )

    print("R6 add-on installation complete.", flush=True)

if __name__ == "__main__":
    try:
        if len(sys.argv) != 2:
            raise RuntimeError("Usage: py -3.11 -m blender.install_addon <blender.exe>")
        install(sys.argv[1])
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr, flush=True)
        raise SystemExit(1)