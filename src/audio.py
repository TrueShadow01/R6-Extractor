"""Extract embedded Wwise streams from Siege soundmedia and soundbank archives"""

import shutil
import struct

from pathlib import Path
from tempfile import TemporaryDirectory

from app_runtime import run_external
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
                yield f"{start:016X}", data[start:end]
        elif "_soundbank" in archive.stem.lower():
            for offset in iter_container_offsets(data):
                payload = read_container(data, offset)
                for start, end in _wem_ranges(payload):
                    yield f"{offset:016X}_{start:X}", payload[start:end]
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
    with TemporaryDirectory(dir=folder) as temp:
        for name, data in _archive_wems(archive):
            wem = Path(temp) / f"{name}.wem"
            wem.write_bytes(data)
            wav = Path(wem_to_wav(wem, exe))
            wem.replace(folder / wem.name)
            wav.replace(folder / wav.name)
            count += 1
            print(wav.name, flush=True)
            if count == args.limit:
                break

    print(f"Decoded {count} stream(s) to {folder}")
    return 0 if count else 1