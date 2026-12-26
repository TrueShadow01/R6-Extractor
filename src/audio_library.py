"""Catalog and retrieve individual audio streams from the installed game"""

import hashlib
import json
import re
import shutil
import struct

from pathlib import Path
from tempfile import TemporaryDirectory

from src.audio import _archive_wems, wem_to_wav
from src.audio_names import AudioNames
from src.parser import map_archive, read_container
from src import game_paths

def inventory(game):
    archives = sorted({*game.glob("*_soundmedia*.forge"), *game.glob("*_soundbank*.forge")})
    dependencies = [game / game_paths.REGISTRY_ARCHIVE, game / game_paths.UI_ARCHIVE]
    stamps = {}
    for path in [*archives, *dependencies]:
        if path.is_file():
            stat = path.stat()
            stamps[path.name] = (stat.st_size, stat.st_mtime_ns)

    version = json.dumps([2, str(game.resolve()), stamps], sort_keys=True)
    return archives, stamps, hashlib.sha256(version.encode()).hexdigest()

def build_catalog(game, cache):
    archives, stamps, signature = inventory(game)
    if not archives:
        raise ValueError("No audio archives found. Check the game folder in Settings.")

    names = AudioNames(game)
    rows = []
    for number, path in enumerate(archives, 1):
        print(f"Reading archive {number}/{len(archives)}: {path.name}", flush=True)
        for key, wem, media_id in _archive_wems(path):
            labels = names.describe(wem, media_id)
            rows.append([path.name, key, len(wem), " | ".join(labels)])

    if inventory(game)[2] != signature:
        raise ValueError("Game files changed during indexing. Reopen the Audio tab.")

    cache.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=cache.parent) as temp:
        staged = Path(temp) / "catalog.json"
        with staged.open("w", encoding="utf-8") as file:
            json.dump([signature, stamps, rows], file, ensure_ascii=False, separators=(",", ":"))
        staged.replace(cache)

def read_clip(path, key, size):
    offsets = [int(value, 16) for value in key.split("_")]
    with map_archive(path) as archive:
        if len(offsets) == 1:
            source, start = archive, offsets[0]
        else:
            container, start = offsets
            source = read_container(archive, container)
        data = source[start:start + size]

    if len(data) != size or size < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE" or struct.unpack_from("<I", data, 4)[0] + 8 != size:
        raise ValueError(f"Audio location changed: {path.name} / {key}")
    return data

def write_clips(game, request):
    options = json.loads(request.read_text(encoding="utf-8"))
    mode = options["mode"]
    if mode not in ("preview", "wav", "wem"):
        raise ValueError(f"Unknown audio operation: {mode}")

    target = Path(options["target"])
    with TemporaryDirectory() as temp:
        wem = Path(temp) / "input.wem"
        for number, (archive, key, size, label) in enumerate(options["rows"], 1):
            path = game / archive
            stat = path.stat()
            if [stat.st_size, stat.st_mtime_ns] != options["stamps"][archive]:
                raise ValueError(f"{archive} changed. Reopen Audio to refresh the library.")

            wem.write_bytes(read_clip(path, key, size))
            output = wem
            if mode != "wem":
                decoded = wem_to_wav(wem)
                if decoded is None:
                    raise FileNotFoundError("vgmstream-cli is missing.")
                output = Path(decoded)

            if mode == "preview":
                shutil.copyfile(output, target)
                return

            title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", label.partition(" | ")[0])
            title = " ".join(title.split())[:72].rstrip(" .")
            stem = f"{key}_{title}" if title else key
            folder = target / path.stem
            folder.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=folder) as stage:
                staged = Path(stage) / "clip"
                shutil.copyfile(output, staged)
                staged.replace(folder / f"{stem}.{mode}")

            print(f"Exported {number}/{len(options['rows'])}: {stem}", flush=True)

def worker(arguments):
    action, game, destination = arguments
    if action == "index":
        build_catalog(Path(game), Path(destination))
    elif action == "clips":
        write_clips(Path(game), Path(destination))
    else:
        raise ValueError(f"Unknown audio library worker: {action}")
    return 0
