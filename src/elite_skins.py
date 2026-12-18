"""Discover Elite uniform and headgear pairs in the installed game registry"""

from dataclasses import dataclass
from pathlib import Path

from src import operator_registry as registry
from src.audio_names import english_subtitles

@dataclass(frozen=True)
class EliteOutfit:
    operator_uid: int
    name: str
    body: registry.DefaultPart
    head: registry.DefaultPart

    @property
    def uid(self) -> int:
        """Stable selection ID for preview cache and completed exports"""
        return self.body.item_uid

    @property
    def body_item_uid(self) -> int:
        return self.body.item_uid

    @property
    def head_item_uid(self) -> int:
        return self.head.item_uid

def _elite_part(item_uid, appearance):
    data = appearance.data
    if data[29:34] != bytes.fromhex("d561d22f01") or data[74:79] != b"\x03" * 5:
        raise ValueError(f"Unknown Elite appearance layout {appearance.uid:016X}")

    count = registry._u32(data, 79)
    if not 1 <= count <= 4096:
        raise ValueError(f"Invalid Elite model count in {appearance.uid:016X}")

    primary = registry._unpack(f"<{count}Q", data, 83)
    if 0 in primary:
        raise ValueError(f"Null Elite model UID in {appearance.uid:016X}")

    return registry.DefaultPart(item_uid, appearance.uid, (primary,))

def read_elite_outfits(game: str | Path) -> tuple[EliteOutfit, ...]:
    snapshot = registry.load_registry_snapshot(Path(game) / "datapc64.forge")
    return elite_outfits(snapshot)

def elite_outfits(snapshot: registry.RegistrySnapshot) -> tuple[EliteOutfit, ...]:
    records = snapshot.records
    roster = set(snapshot.roster)
    strings = english_subtitles(snapshot.archive.parent)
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
            appearance = registry._record(records, appearance_uid, registry.APPEARANCE_TYPE)

            if key not in strings:
                raise ValueError(f"Missing English outfit name {key:016X}")

            decode, start, stop = strings[key]
            name = decode(start, stop)

            parts = pairs.setdefault((owner, name), {})
            if item.file_type in parts:
                raise ValueError(f"Duplicate Elite outfit part for {owner:016X}: {name}")

            parts[item.file_type] = _elite_part(item.uid, appearance)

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