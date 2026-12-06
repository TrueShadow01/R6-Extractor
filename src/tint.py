"""Experimental reconstruction of shader 841DC11F9's color stage"""

import math
import struct
from dataclasses import replace
from pathlib import Path

from PIL import Image, ImageMath
from functools import lru_cache

from src.tint_pattern import bake_pattern_material

SHADER = 0x841DC11F9
# Source-checked materials using legacy A/B tint layout
LEGACY_TINT_MATERIALS = frozenset({
    0x109D4D3E4, 0x109D4D380,                   # Echo
    0xFA8CC0ACD, 0xFA8CC0A93,                   # Ela
    0x96C7A2832, 0x96C7A3CFB, 0x96C7A2723,      # IQ
    0x96C7A4020, 0x96C7A2757,
    0x995497897, 0x995497822, 0x9954978B3,      # Mute
    0x995497909, 0x99549791D, 0x9954978F5,      # Smoke
    0x75D0E20AF,
})
PREFIX = struct.pack("<III", 0xFBF80000, 0, 0xF2CE7E39)

def read_tint_parameters(blob):
    start = blob.find(PREFIX)
    if start < 0 or start + 188 > len(blob):
        return ()

    classes = [
        struct.unpack_from("<I", blob, start + offset)[0]
        for offset in (20, 88)
    ]
    if classes != [0x2BB649C7, 0x2BB649C7]:
        return ()

    colors = [
        struct.unpack_from("<4f", blob, start + offset)
        for offset in (40, 56, 108, 124, 140, 156, 172)
    ]
    if not all(math.isfinite(v) for color in colors for v in color):
        return ()
    if not all(0 <= v <= 1 for color in colors for v in color[:3]):
        return ()

    selectors = []
    for offset in (24, 92):
        method, role, uid = struct.unpack_from("<IIQ", blob, start + offset)
        selectors.extend((method, role, uid & 0xFFFFFFFF, uid >> 32))

    return tuple((f"TintSource{name}", tuple(color)) for name, color in zip("ABCDEFG", colors)) + (("TintSourceSelectors", tuple(selectors)),)

_TINT_LINEAR = tuple(
        value / 12.92
        if value <= 0.04045
        else ((value + 0.055) / 1.055) ** 2.4
        for value in (n / 255 for n in range(256))
    )

@lru_cache(maxsize=512)
def _tint_lookup_row(gain):
    """Reuse identical gain rows without changing color calculation"""
    row = bytearray()

    for value in _TINT_LINEAR:
        value = max(0.0, min(1.0, value * gain))
        encoded = (
            12.92 * value
            if value <= 0.0031308
            else 1.055 * value ** (1 / 2.4) - 0.055
        )
        row.append(round(encoded * 255))

    return bytes(row)

def tint_image(source, colors, custom_mask=None, *, apply_region_colors=True):
    rgba = source.convert("RGBA")
    alpha = rgba.getchannel("A")

    # A/B use 0.5 as neutral
    a, b = colors[:2]

    def linear_region(color):
        return tuple(
            value / 12.92
            if value < 0.04045
            else ((value + 0.055) / 1.055) ** 2.4
            for value in color[:3]
        ) + (color[3],)

    c, d, e, f, g = (linear_region(color) for color in colors[2:])

    if custom_mask is not None:
        custom_mask = linear_region(tuple(custom_mask) + (1.0,))[:3]

    channels = []

    for channel in range(3):
        table = bytearray()

        for alpha_byte in range(256):
            opacity = alpha_byte / 255
            weight = max(0.0, min(1.0, 2 * opacity - 1))
            low = max(0.0, min(1.0, opacity - weight))

            tint = (0.5 + (a[channel] - 0.5) * low) * (1 - weight)
            tint += b[channel] * weight
            gain = 2 * tint

            category = round(2 * opacity) if apply_region_colors else 0
            if category == 2:
                if custom_mask is not None:
                    gain *= custom_mask[channel]
                else:
                    gain *= c[channel] * e[3]
            elif category == 1:
                gain *= g[channel]

            table.extend(_tint_lookup_row(gain))

        indices = ImageMath.lambda_eval(
            lambda args: args["alpha"] * 256 + args["channel"],
            alpha=alpha.convert("I"),
            channel=rgba.getchannel(channel).convert("I")
        )
        channels.append(indices.point(table, "L"))
    return Image.merge("RGBA", (*channels, alpha))

def bake_tinted_material(slot, output_directory):
    if slot.shader_uid == 0x4787DF5D80 and slot.material_uid in {0x112673ED, 0xD01AF883}:
        if not slot.diffuse or slot.solid_color is None:
            raise ValueError("Castle panel paint texture or color is missing")

        directory = Path(output_directory)
        filename = f"{slot.material_uid:016X}_paint.png"
        with Image.open(directory / slot.diffuse) as source:
            rgba = source.convert("RGBA")
            rgb = rgba.convert("RGB")
            tables = [
                round(value * channel)
                for channel in slot.solid_color[:3]
                for value in range(256)
            ]
            painted = Image.composite(rgb, rgb.point(tables), rgba.getchannel("A"))
            painted.save(directory / filename)
        return replace(slot, diffuse=filename, solid_color=None)

    if slot.shader_uid == 0x99E2C947 and slot.material_uid in LEGACY_TINT_MATERIALS:
        uniforms = dict(slot.shader_uniforms)
        marker = "ExperimentalLegacyABTintV1"
        if marker in uniforms:
            return slot

        names = [f"TintSource{name}" for name in "ABCDEFG"]
        if not slot.diffuse or any(name not in uniforms for name in names):
            raise ValueError(f"Missing legacy tint parameters: {slot.material_uid:016X}")
        if tuple(uniforms.get("TintSourceSelectors", ())) != (0, 7, 0, 0, 0, 3, 0, 0):
            raise ValueError(f"Unsupported legacy tint selectors: {slot.material_uid:016X}")

        # Always use original albedo when upgrading older ela bake
        textures = dict(slot.shader_textures)
        source_name = textures.get("SourceAlbedo", slot.diffuse)
        old_markers = {"ExperimentalElaCapTintV1", "ExperimenalElaCapTintV1"} # 2nd value is a typo which I introduced with the ela cap fix
        if old_markers.intersection(uniforms) and "SourceAlbedo" not in textures:
            raise ValueError("The previous Ela bake has no SourceAlbedo. Re-export it.")

        directory = Path(output_directory)
        filename = f"{slot.material_uid:016X}_experimental_ab_tint_v1.png"
        with Image.open(directory / source_name) as source:
            baked = tint_image(source, [uniforms[name] for name in names], apply_region_colors=False)
            baked.save(directory / filename, compress_level=3)

        print(f"Experimental A/B tint: {slot.material_uid:016X}", flush=True)
        return replace(
            slot,
            diffuse=filename,
            solid_color=(
                slot.solid_color
                if slot.material_uid in {
                    0x0000000995497897,
                    0x0000000995497909,
                    0x000000099549791D
                } and slot.solid_color is not None
                else (1.0, 1.0, 1.0, 1.0)
            ),
            shader_textures=tuple(
                item for item in slot.shader_textures if item[0] != "SourceAlbedo"
            ) + (("SourceAlbedo", source_name),),
            shader_uniforms=tuple(
                item for item in slot.shader_uniforms if item[0] not in old_markers
            ) + ((marker, (1.0,)),),
        )

    if slot.shader_uid != SHADER:
        return slot
    if not slot.diffuse:
        return replace(slot, fallback_reason="Tint bake skipped. No base albedo was resolved.")

    uniforms = dict(slot.shader_uniforms)
    if "ExperimentalTintRegionSRGBV3" in uniforms:
        return slot

    selectors = uniforms.get("TintSourceSelectors", ())
    names = [f"TintSource{name}" for name in "ABCDEFG"]

    if len(selectors) != 8 or any(name not in uniforms for name in names):
        missing = [name for name in names if name not in uniforms]
        if len(selectors) != 8:
            missing.append(f"TintSourceSelectors ({len(selectors)}/8 values)")
        reason = "Tint bake skipped. Missing or incomplete: " + ", ".join(missing)
        print(f"WARNING: {slot.material_uid:016X}: {reason}", flush=True)
        return replace(slot, fallback_reason=reason)

    # 0 source alpha selects the untinted base color for this shader
    with Image.open(Path(output_directory) / slot.diffuse) as source:
        if source.info.get("siegeSourceAlpha") == "zero":
            return replace(slot, solid_color=(1.0, 1.0, 1.0, 1.0))

    patterned = bake_pattern_material(slot, output_directory, uniforms)
    if patterned is not None:
        return patterned

    first_is_default = selectors[0] == 0 and selectors[1] == 7 and selectors[2] == 0 and selectors[3] == 0
    second_uid = int(selectors[6]) | (int(selectors[7]) << 32)
    second_is_default = selectors[4] == 0 and second_uid == 0

    # Shared spec 119CC47A7 -> Map 119CC47A9 -> Compiled 359E631C7
    # All 64 source pixels are RGBA (128, 128, 128, 255)
    second_is_verified_gray = selectors[4] == 2 and second_uid == 0x119CC47A7 and uniforms["TintSourceE"][3] == 0.0

    if not first_is_default or selectors[5] != 3 or not (second_is_default or second_is_verified_gray):
        textures = dict(slot.shader_textures)
        details = []
        for name, start in (("TintCustom0", 0), ("TintCustom1", 4)):
            mode, role, low, high = map(int, selectors[start:start + 4])
            uid = low | (high << 32)
            image = textures.get(name) or ("unresolved" if uid else "none requested")
            details.append(f"{name}(mode={mode}, role={role}, spec={uid:016X}, image={image})")

        reason = "Tint bake skipped. No supported bake for: " + ", ".join(details) + f", TintSourceE.w={uniforms['TintSourceE'][3]:g}. Using source albedo."
        print(f"WARNING: {slot.material_uid:016X}: {reason}", flush=True)
        return replace(slot, fallback_reason=reason)

    custom_mask = (
        (128 / 255,) * 3
        if second_is_verified_gray
        else None
    )

    directory = Path(output_directory)
    filename = f"{slot.material_uid:016X}_tint_v3.png"

    with Image.open(directory / slot.diffuse) as source:
        baked = tint_image(source, [uniforms[name] for name in names], custom_mask=custom_mask)
        baked.save(directory / filename, compress_level=3)

    fallback_reason = None
    if custom_mask is None:
        fallback_reason = "TintCustom1 has no source UID. High-alpha gain uses linear TintSourceC.rgb * TintSourceE.w."
    mask_description = fallback_reason or "verified shared gray texture"
    print(f"Experimental tint bake: {slot.material_uid:016X} (custom mask: {mask_description})", flush=True)

    extra_uniforms = (("ExperimentalTintRegionSRGBV3", (1.0,)),)
    if custom_mask is not None:
        extra_uniforms += (("ResolvedTintCustomMaskSRGB", custom_mask),)

    return replace(
        slot,
        diffuse=filename,
        solid_color=(1.0, 1.0, 1.0, 1.0),
        shader_textures=slot.shader_textures + (("SourceAlbedo", slot.diffuse),),
        shader_uniforms=slot.shader_uniforms + extra_uniforms,
        fallback_reason=fallback_reason,
    )
