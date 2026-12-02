"""Discover Elite uniform and headgear pairs in the installed game registry"""

from dataclasses import dataclass
from pathlib import Path

from src import operator_registry as registry
from src.audio_names import english_subtitles

@dataclass(frozen=True)
class EliteOutfit:
    operator_uid: int
    name: str
    body_item_uid: int
    head_item_uid: int

def read_elite_outfits(game: str | Path) -> tuple[EliteOutfit, ...]:
    game = Path(game)
    records = registry._read_records(game / "datapc64.forge")
    root = registry._record(records, registry.REGISTRY_UID, registry.REGISTRY_TYPE)

    offset = registry.ROSTER_COUNT_OFFSET
    count = registry._u32(root.data, offset)
    if not 1 <= count <= 512:
        raise ValueError("Invalid operator roster count")

    roster = set(registry._unpack(f"<{count}Q", root.data, offset + 4))
    if len(roster) != count:
        raise ValueError("Duplicate operator in registry")

    strings = english_subtitles(game)
    ui_types = {
        registry.BODY_TYPE: registry.BODY_UI_TYPE,
        registry.HEAD_TYPE: registry.HEAD_UI_TYPE,
    }
    pairs = {}

    for variants in records.values():
        for item in variants:
            if item.file_type not in ui_types:
                continue

            data = item.data
            dependencies = registry._u32(data, 4)
            base = 8 + 8 * dependencies
            if dependencies not in (1, 2) or len(data) != base + 97:
                raise ValueError(f"Unknown cosmetic item layout {item.uid:016X}")

            owner = registry._u64(data, base + 88)
            if owner not in roster:
                continue

            ui_uid = registry._u64(data, base + 37)
            ui = registry._record(records, ui_uid, ui_types[item.file_type]).data
            text, key = registry._localized_text(ui)

            # localized field contains tag, length, optional null terminated UTF-8 text and 8 byte localization key
            key_end = (
                ui.index(registry.TEXT_TAG) + 16
                + len(text.encode("utf-8")) + bool(text)
            )
            if ui[key_end + 9:key_end + 13] != b"\x01\x00\x00\x01":
                continue
            if ui[key_end + 21:key_end + 25] != registry.TEXT_TAG:
                raise ValueError(f"Unknown Elite UI layout {ui_uid:016X}")

            appearance_uid = registry._u64(data, 8)
            registry._record(records, appearance_uid, registry.APPEARANCE_TYPE)

            if key not in strings:
                raise ValueError(f"Missing English outfit name {key:016X}")

            decode, start, stop = strings[key]
            name = decode(start, stop)

            parts = pairs.setdefault((owner, name), {})
            if item.file_type in parts:
                raise ValueError(f"Duplicate Elite outfit part for {owner:016X}: {name}")

            parts[item.file_type] = item.uid

    outfits = []
    for (owner, name), parts in sorted(pairs.items()):
        if parts.keys() != ui_types.keys():
            raise ValueError(f"Incomplete Elite outfit for {owner:016X}: {name}")
        outfits.append(
            EliteOutfit(
                owner,
                name,
                parts[registry.BODY_TYPE],
                parts[registry.HEAD_TYPE]
            )
        )
    return tuple(outfits)