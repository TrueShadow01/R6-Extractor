"""Extract embedded Wwise streams from Siege soundmedia and soundbank archives"""

import re
import shutil
import struct

from pathlib import Path
from tempfile import TemporaryDirectory

from app_runtime import run_external
from src.audio_names import AudioNames
from src.parser import iter_container_offsets, map_archive, read_container

def _wem_ranges(data):
    pos = 0
    while (start := data.find(b"RIFF", pos)) >= 0:
        pos = start + 4
        if start + 20 > len(data) or data[start + 8:start + 16] != b"WAVEfmt ":
            continue

        end = start + 8 + struct.unpack_from("<I", data, start + 4)[0]
        if end > len(data):
            continue

        cursor = start + 12
        while cursor + 8 <= end:
            tag, size = struct.unpack_from("<4sI", data, cursor)
            chunk_end = cursor + 8 + size
            if chunk_end > end:
                break
            if tag == b"data" and size:
                yield start, end
                pos = end
                break
            cursor = chunk_end + (size & 1)

def extract_wems(data, out_dir, prefix="sound"):
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for start, end in _wem_ranges(data):
        path = folder / f"{prefix}_{start:X}.wem"
        path.write_bytes(data[start:end])
        paths.append(str(path))
    return paths

def _decoder():
    bundled = (
        Path(__file__).resolve().parents[1]
        / "third_party" / "vgmstream-win64" / "vgmstream-cli.exe"
    )
    return str(bundled) if bundled.is_file() else shutil.which("vgmstream-cli")

def wem_to_wav(wem_path, vgmstream=None):
    exe = _decoder() if vgmstream is None else shutil.which(vgmstream)
    if exe is None:
        return None

    wav = Path(wem_path).with_suffix(".wav")
    with TemporaryDirectory(dir=wav.parent) as temp:
        staged = Path(temp) / "audio.wav"
        result = run_external(
            [exe, "-i", "-o", str(staged), str(wem_path)],
            capture_output=True, text=True, errors="replace"
        )
        if result.returncode or not staged.is_file() or staged.stat().st_size <= 44:
            detail = (result.stderr or result.stdout).strip()
            raise ValueError(f"vgmstream failed for {wem_path}: {detail}")
        staged.replace(wav)
    return str(wav)

def _archive_wems(archive):
    with map_archive(archive) as data:
        if data[:9] != b"scimitar\x00":
            raise ValueError(f"Invalid Forge header: {archive}")

        if "_soundmedia" in archive.stem.lower():
            for start, end in _wem_ranges(data):
                yield f"{start:016X}", data[start:end], None
        elif "_soundbank" in archive.stem.lower():
            for offset in iter_container_offsets(data):
                payload = read_container(data, offset)
                for start, end in _wem_ranges(payload):
                    media_id = None
                    if start >= 16 and payload[start - 16:start - 12] == b"\xa3\x11\x74\x42" and struct.unpack_from("<I", payload, start - 4)[0] == end - start:
                        value = struct.unpack_from("<Q", payload, start - 12)[0]
                        if value <= 0xFFFFFFFF:
                            media_id = value
                    yield f"{offset:016X}_{start:X}", payload[start:end], media_id
        else:
            raise ValueError("Select a Siege soundmedia or soundbank .forge file")

def command_audio(args):
    archive = Path(args.input).resolve()
    if args.limit < 0:
        raise ValueError("--limit must be zero or positive")

    exe = _decoder()
    if exe is None:
        raise FileNotFoundError("vgmstream-cli is missing from third_party/vgmstream-win64 and PATH")

    folder = Path(args.output).resolve() / archive.stem
    folder.mkdir(parents=True, exist_ok=True)
    count = 0
    query = args.search.strip().casefold()
    names = AudioNames(archive.parent)
    with TemporaryDirectory(dir=folder) as temp:
        for key, data, media_id in _archive_wems(archive):
            labels = names.describe(data, media_id)
            description = " | ".join(labels)
            if query and query not in f"{key} {description}".casefold():
                continue

            title = labels[0] if labels else ""
            safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title)
            safe = " ".join(safe.split())[:72].rstrip(" .")
            stem = f"{key}_{safe}" if safe else key

            # keep vgmstream's temp input path short on windows
            wem = Path(temp) / "input.wem"
            wem.write_bytes(data)
            wav = Path(wem_to_wav(wem, exe))
            wem.replace(folder / f"{stem}.wem")
            wav.replace(folder / f"{stem}.wav")

            count += 1
            print(f"{stem}.wav  {description}".rstrip(), flush=True)
            if count == args.limit:
                break
    if query and not count:
        print(f"No streams matched {args.search!r}")
        return 0

    print(f"Decoded {count} stream(s) to {folder}")
    return 0 if count else 1
