"""Resolve Siege WEM cue labels, English subtitles and direct Wwise play events"""

import re
import struct

from collections import defaultdict
from functools import cache, cached_property

from src.index import scan_archive
from src.parser import map_archive, read_container
from src import game_paths

def chunks(data, start, end, *, padded=False):
    while start + 8 <= end:
        tag, size = struct.unpack_from("<4sI", data, start)
        body = start + 8
        if body + size > end:
            return
        yield tag, body, body + size
        start = body + size + (size & 1 if padded else 0)

def cue_labels(wem):
    for tag, body, end in chunks(wem, 12, len(wem), padded=True):
        if tag != b"LIST" or wem[body:body + 4] != b"adtl":
            continue

        for kind, start, stop in chunks(wem, body + 4, end, padded=True):
            if kind == b"labl" and 4 < stop - start <= 256:
                yield wem[start + 4:stop].rstrip(b"\0").decode("utf-8", "replace")

def subtitle_table(blob):
    escape, count = struct.unpack_from(">HH", blob)
    if escape != 254:
        raise ValueError("Unknown subtitle encoding")

    end = 4 + count * 4
    pairs = list(struct.iter_unpack(">HH", blob[4:end]))

    @cache
    def expand(index):
        left, right = pairs[index]
        if right == 0:
            return bytes([left])
        return expand(right) + expand(left)

    def decode(start, stop):
        tokens = iter(blob[start:stop])
        words = []
        for value in tokens:
            if value == 254:
                value += next(tokens)
            elif value == 255:
                value = (next(tokens) << 8) | next(tokens)
            words.append(expand(value + 1))
        return b"".join(words).decode("utf-8")

    groups = struct.unpack_from(">H", blob, end)[0]
    start = end + 2
    rows = {}
    for base, data, sizes in struct.iter_unpack(">QII", blob[start:start + groups * 16]):
        extra, first = struct.unpack_from(">HH", blob, sizes)
        spans = blob[sizes + 4:sizes + 4 + extra * 4]
        previous = 0
        for delta, limit in [(0, first), *struct.iter_unpack(">HH", spans)]:
            if limit < previous or data + limit > len(blob):
                raise ValueError("Invalid subtitle span")
            rows[base + delta] = (decode, data + previous, data + limit)
            previous = limit
    return rows

def english_subtitles(game):
    rows = {}
    path = game / game_paths.REGISTRY_ARCHIVE
    if path.is_file():
        with map_archive(path) as archive:
            for record in scan_archive(path):
                if record.file_type != 0x426ABC73:
                    continue
                raw = read_container(archive, record.container_offset)
                p = record.metadata.data_offset
                language = struct.unpack_from("<I", raw, p + 8)[0]
                if language == 1:
                    size = struct.unpack_from("<I", raw, p + 28)[0]
                    rows.update(subtitle_table(raw[p + 32:p + 32 + size]))
    return rows

def event_candidates(game):
    names = defaultdict(set)
    path = game / game_paths.UI_ARCHIVE
    if path.is_file():
        with map_archive(path) as archive:
            for record in scan_archive(path):
                if record.file_type not in (0xED17FEB1, 0x45AA1482):
                    continue
                raw = read_container(archive, record.container_offset)
                for word in set(re.findall(rb"\bPlay_[A-Za-z0-9_]+\b", raw)):
                    key = 2166136261
                    for byte in word.lower():
                        key = ((key * 16777619) & 0xFFFFFFFF) ^ byte
                    names[key].add(word.decode("ascii"))
    return {key: next(iter(values)) for key, values in names.items() if len(values) == 1}

def direct_events(raw, start, end, names):
    """Follow a single play action to a sound object in the same bank"""
    objects = {}
    pos = start + 4
    while pos + 9 <= end:
        kind, size, uid = struct.unpack_from("<BII", raw, pos)
        if size < 4 or pos + 5 + size > end:
            return
        objects[uid] = kind, raw[pos + 9:pos + 5 + size]
        pos += 5 + size

    if pos != end or len(objects) != struct.unpack_from("<I", raw, start)[0]:
        return

    for uid in objects.keys() & names.keys():
        kind, event = objects[uid]
        if kind != 4 or len(event) != 5 or event[0] != 1:
            continue

        action_id = struct.unpack_from("<I", event, 1)[0]
        kind, action = objects.get(action_id, (0, b""))
        if kind != 3 or len(action) < 6 or action[:2] != b"\x03\x04":
            continue

        sound_id = struct.unpack_from("<I", action, 2)[0]
        kind, sound = objects.get(sound_id, (0, b""))
        if kind == 2 and len(sound) >= 9:
            yield names[uid], struct.unpack_from("<I", sound, 5)[0]

def event_names(game):
    candidates = event_candidates(game)
    targets = defaultdict(set)
    if candidates:
        for path in sorted(game.glob("*_soundbank*.forge")):
            with map_archive(path) as archive:
                for record in scan_archive(path):
                    if record.file_type != 0x82688E42:
                        continue
                    raw = read_container(archive, record.container_offset)
                    p = record.metadata.data_offset
                    start = p + 16
                    end = start + struct.unpack_from("<I", raw, p + 12)[0]
                    if end > len(raw) or raw[start:start + 4] != b"BKHD":
                        continue
                    if struct.unpack_from("<I", raw, start + 8)[0] != 154:
                        continue
                    for tag, body, stop in chunks(raw, start, end):
                        if tag == b"HIRC" and stop >= body + 4:
                            for name, media_id in direct_events(raw, body, stop, candidates):
                                targets[name].add(media_id)
    by_media = defaultdict(list)
    for name, ids in sorted(targets.items()):
        if len(ids) == 1:
            by_media[next(iter(ids))].append(name)
    return by_media

class AudioNames:
    def __init__(self, game):
        self.game = game

    def _load(self, reader):
        try:
            return reader(self.game)
        except (OSError, ValueError, RuntimeError, struct.error) as error:
            print(f"Audio name lookup skipped ({reader.__name__}): {error}")
            return {}

    @cached_property
    def subtitles(self):
        return self._load(english_subtitles)

    @cached_property
    def events(self):
        return self._load(event_names)

    def describe(self, wem, media_id):
        labels = list(cue_labels(wem))
        oasis = {
            value for value in labels
            if re.fullmatch(r"OasisID(?:[0-9]+|0x[0-9A-Fa-f]+)", value)
        }
        if len(oasis) == 1:
            label = oasis.pop()
            value = label[7:]
            if value.startswith("0x"):
                key = int(value, 16)
            else:
                key = 0x6500000000000000 | int(value)

            row = self.subtitles.get(key)
            if row:
                decode, start, stop = row
                try:
                    return [decode(start, stop), label]
                except (UnicodeError, IndexError, StopIteration, ValueError, RecursionError):
                    pass
            return [label]
        if media_id is not None and media_id in self.events:
            return self.events[media_id]

        return [
            re.sub(r"^EXPORT THIS\s*-\s*", "", value.strip(), flags=re.I)
            for value in labels
            if re.match(r"^(EXPORT THIS\s*-|Match Intro Stinger$)", value.strip(), re.I)
        ]
