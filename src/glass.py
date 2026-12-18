"""Select intact glass geometry and apply lens preview settings"""

import math
import hashlib
import struct
from dataclasses import replace

GLASS_PROFILES = {
    # Inspected shield panes
    (0x3327005AD, 0x731C35563): (0.22, 0.08, 1.5),
    (0x3BD13B9E, 0x56572D7F93): (0.22, 0.08, 1.5),
    # Mozzie's external sight definition is unavailable
    (None, 0x36D604A6): (0.22, 0.08, 1.5),
    # Valkyrie Black Eye upper dome
    (0x000000003BD13B9E, 0x00000006EA53F13A): (0.18, 0.08, 1.5),
    # Castle: black, opaque visor
    (0x0000000841DC11F9, 0x0000000A1C33B4E0): (1.0, 0.08, 1.5),
    # Shared clear lenses including Blitz, Sledge and Ace's lamp
    (0x000000003BD13B9E, 0x00000001134CB4E0): (0.12, 0.08, 1.5),
    # Individually identified, untextured lens materials
    (0x000000003BD13B9E, 0x000000167CE4C172): (0.22, 0.08, 1.5),
    (0x000000003BD13B9E, 0x0000005B35F8027F): (0.22, 0.08, 1.5),
    (0x000000003BD13B9E, 0x000000207BA7F9D2): (0.22, 0.08, 1.5),
    (0x000000003BD13B9E, 0x000000162B4A763C): (0.22, 0.08, 1.5),
    (0x000000003BD13B9E, 0x0000001708A03E1C): (0.22, 0.08, 1.5),
    (0x000000003BD13B9E, 0x00000061CE5AA613): (0.22, 0.08, 1.5),
    (0x000000003BD13B9E, 0x00000056E92BCC64): (1.0, 0.08, 1.5),  # Sentry
    (0x000000003BD13B9E, 0x0000005F69BB983F): (1.0, 0.08, 1.5),  # Striker
    (0x00000000523BA2BF, 0x0000001987553C8E): (0.22, 0.08, 1.5),
}

GLASS_APPROXIMATION = (
    "Experimental thin glass: source RGB and normals, approximate coverage, "
    "roughness and IOR, studio reflections, no refraction or game shader parity."
)

# Current source geometry, material and UV evidence
# Counts deliberately guard against reusing these atlas regions after an asset/layout change
LENS_REGIONS = {
    (0x00000009D00E1FFB, 0x0000000A8717A57B): ((0.216, 0.323, 0.598, 0.653), 1529, 112),
    (0x0000000FF51C27F0, 0x0000000B0BABF6F7): ((0.237, 0.367, 0.008, 0.082), 2441, 68),
    (0x00000009D00DE165, 0x0000000A8715DE27): ((0.350, 0.980, 0.230, 0.400), 568, 72),
    (0x00000026FDC82372, 0x00000026FDC823B3): ((0.497, 0.638, 0.257, 0.669), 3514, 94),
}

def _lens_geometry_fingerprint(part):
    digest = hashlib.sha256()
    digest.update(struct.pack("<IIII", len(part.vertices), len(part.normals), len(part.uvs), len(part.islands)))
    for values, width in ((part.vertices, 3), (part.normals, 3), (part.uvs, 2)):
        for value in values:
            digest.update(struct.pack("<" + "f" * width, *value))

    for island in part.islands:
        digest.update(struct.pack("<I", len(island.faces)))
        for face in island.faces:
            digest.update(struct.pack("<III", *face))
    return digest.hexdigest()

_CLEAN_SHIELDS = {
    0x2576EB0E82, # Standard defender deployable shield
    0x3F3936A334, 0x2E78D1D7D0, 0x46B1161F22, 0x60C4EE7E3B,
    0x5DB5BC2B2A, 0x55DC2F2157, 0x6047CFF9C4,
}

# Each ring follows the source perimeter of one rigid Clash glass section.
_CLASH_RINGS = (
    (19225, 19218, 19255, 19292, 19298, 19304, 19303, 19231),
    (19877, 20538, 20539, 19662, 19625, 19622, 19617, 20845,
     20876, 19270, 19330, 19333, 19338, 19343, 19346, 19879),
    (20750, 20763, 20500, 19909, 19908, 19924, 20718, 20726),
    (19519, 19510, 19555, 19595, 19599, 19603, 19604, 19529),
    (20780, 20797, 20482, 20223, 20235, 20520, 19681, 20813),
    (19777, 20196, 20239, 19775),
    (20215, 20440, 20447, 20207),
)

def prepare_intact_glass(model_uid, parts, slots):
    camera = model_uid == 0x10463D49ED
    if not camera and model_uid not in _CLEAN_SHIELDS:
        return parts, slots

    materials = list(slots)
    result = []
    for part in parts:
        islands = []
        for island in part.islands:
            index = island.material_id
            slot = slots[index]
            uid = slot.material_uid

            if camera:
                housing = part.uid == 0x10463D49ED
                if housing and uid in {0x1FEB891DA1, 0x731C3554E}:
                    continue
                clear = housing and uid == 0x12A9736EBF
            else:
                clash_pane = model_uid == 0x60C4EE7E3B and uid == 0x6A9F01154
                if clash_pane:
                    expected = "a645c2546b125c27c5fa1db27916daa223a074f2a9b03df5977663ebc34e0cb0"
                    if _lens_geometry_fingerprint(part) != expected:
                        raise ValueError("Clash shield glass geometry changed")

                    faces = tuple(
                        (ring[0], ring[i], ring[i + 1])
                        for ring in _CLASH_RINGS
                        for i in range(1, len(ring) - 1)
                    )
                    island = replace(island, faces=faces)
                elif slot.shader_uid == 0x83A0CD9B3 or uid in {
                    0x6A9F01154, 0x65669876F, 0x54FE600A5D,
                    0x884C32405, 0x731C3554E,
                }:
                    continue
                clear = clash_pane or uid in {0x5FD044FE69, 0x5C3FBDF65E}
            if clear:
                profile = ("ExperimentalGlassLensV1", (0.12, 0.08, 1.5))
                materials[index] = replace(
                    slot,
                    diffuse=None,
                    normal=None,
                    specular=None,
                    shader_textures=(),
                    shader_uniforms=(*slot.shader_uniforms, profile),
                )
            islands.append(island)
        result.append(replace(part, islands=tuple(islands)))
    return tuple(result), tuple(materials)

def _select_lens_faces(part, island, slot):
    key = (part.uid, slot.material_uid)

    if key == (0x00000009D00DFE37, 0x0000000A87160102):
        # Fuze: frame and lens UV bounds overlap
        expected = (
            "c6bfc73cfee0f14fbb39d450d3d1e9a2"
            "d0d4e592938cabf704a83a348fa509a7"
        )
        if slot.shader_uid != 0x0000000841DC11F9 or len(island.faces) != 4934 or _lens_geometry_fingerprint(part) != expected:
            print(f"WARNING: Glass geometry changed for {part.uid:016X}. Keeping its original material")
            return None

        faces = tuple(island.faces)

        # lens triangles occur in several source index buffer regions
        lens_indices = {25, 52, 716, 719, 721, 726, 3751, 3752, *range(3753, 3889)}
        return (
            tuple(face for index, face in enumerate(faces) if index not in lens_indices),
            tuple(face for index, face in enumerate(faces) if index in lens_indices)
        )

    region = LENS_REGIONS.get(key)
    if region is None:
        return None

    (u0, u1, v0, v1), total, expected = region
    lens, opaque = [], []

    for face in island.faces:
        inside = all(
            u0 <= part.uvs[index][0] <= u1
            and v0 <= part.uvs[index][1] <= v1
            for index in face
        )
        (lens if inside else opaque).append(face)

    if len(island.faces) != total or len(lens) != expected:
        print(f"WARNING: Glass atlas layout changed for {part.uid:016X}. Keeping its original material")
        return None

    return tuple(opaque), tuple(lens)

def split_atlas_lenses(parts, material_textures):
    """Preserve geometry/weights, assign verified lens faces a derived slot"""
    if not material_textures:
        return parts, material_textures

    slots = list(material_textures)
    result = []

    for part in parts:
        islands = []
        changed = False

        for island in part.islands:
            if not 0 <= island.material_id < len(material_textures):
                islands.append(island)
                continue

            slot = material_textures[island.material_id]
            selected = _select_lens_faces(part, island, slot)

            if selected is None:
                islands.append(island)
                continue

            opaque, lens = selected

            profile = (
                (1.0, 0.08, 1.5)
                if (part.uid, slot.material_uid) in {
                    (0x0000000FF51C27F0, 0x0000000B0BABF6F7),  # Zofia
                    (0x00000009D00DE165, 0x0000000A8715DE27),  # Pulse
                }
                else (0.22, 0.08, 1.5)
            )

            derived = replace(
                slot,
                shader_uniforms=(*slot.shader_uniforms, ("ExperimentalGlassLensV1", profile),)
            )

            index = len(slots)
            slots.append(derived)
            islands.append(replace(island, faces=tuple(opaque)))
            islands.append(replace(island, material_id=index, faces=tuple(lens)))
            changed = True
        result.append(replace(part, islands=tuple(islands)) if changed else part)

    return tuple(result), tuple(slots)

def apply_optical_preview(material, slot):
    """Attach opt-in rendering metadata and a vanilla glTF alpha fallback"""
    shader = slot.shader_uid
    profile = GLASS_PROFILES.get((shader, slot.material_uid))
    isolated = dict(slot.shader_uniforms).get("ExperimentalGlassLensV1")

    if isolated is not None:
        profile = isolated

    # Black Eye: source colors with optical response
    camera_materials = {
        (0x000000003BD13B9E, 0x00000006EA53F13A),
        (0x0000000040D7FCF0, 0x00000006EA53F15A),
        (0x00000003327005AD, 0x000000073FA82522)
    }
    if (shader, slot.material_uid) in camera_materials:
        material.setdefault("extras", {})["siegeMaterialApproximation"] = (
            "Black Eye source material color. Approximate texture modulation."
        )

    if (shader, slot.material_uid) == (
        0x0000000040D7FCF0,
        0x00000006EA53F15A
    ):
        material["emissiveFactor"] = list(material["pbrMetallicRoughness"]["baseColorFactor"][:3])
        material["extras"]["siegeMaterialApproximation"] += (
            " Cyan Indicator uses approximate unit emission. Game Light states are not reproduced."
        )

    if shader == 0x0000000099E2C950:
        profile = (0.12, 0.08, 1.5)

    if profile is not None:
        extras = material.setdefault("extras", {})
        extras["siegeGlassPreviewV1"] = list(profile)
        extras["siegeOpticalApproximation"] = GLASS_APPROXIMATION

        pbr = material["pbrMetallicRoughness"]
        pbr["baseColorFactor"][3] = profile[0]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = profile[1]

        # Alibi uses a single sheet for the amber visor
        if (shader, slot.material_uid) == (0x523BA2BF, 0x1987553C8E):
            material["doubleSided"] = True

        if (shader, slot.material_uid) == (0x0000000841DC11F9, 0x0000000A1C33B4E0):
            pbr["baseColorFactor"][:3] = [channel * 0.04 for channel in pbr["baseColorFactor"][:3]]
            extras["siegeOpticalApproximation"] += (" Castle opaque black tint is a approximation.")

        if isolated is not None and shader == 0x0000000099E2C947 and slot.material_uid == 0x0000000B0BABF6F7:
            # Zofia: lens-only tint
            pbr["baseColorFactor"][:3] = [
                channel * 0.08
                for channel in pbr["baseColorFactor"][:3]
            ]
            extras["siegeOpticalApproximation"] += (
                " Zofia lens darkening is an artistic approximation."
            )

        material["alphaMode"] = "OPAQUE" if profile[0] >= 1.0 else "BLEND"
        material.pop("alphaCutoff", None)
        return

    if shader != 0x0000002B188360D9:
        return

    uniforms = dict(slot.shader_uniforms)
    exponent = uniforms.get("FresnelExponent", ())
    depth = uniforms.get("DepthScale", ())

    if slot.solid_color is None or len(exponent) != 1 or len(depth) != 1 or not math.isfinite(exponent[0]) or exponent[0] <= 0 or not math.isfinite(depth[0]) or depth[0] <= 0:
        raise ValueError("Missing or invalid source eye-overlay properties. Regenerate using the current material parser")

    alpha = slot.solid_color[3]
    extras = material.setdefault("extras", {})
    extras["siegeEyeOverlayPreviewV1"] = [alpha, exponent[0]]
    extras["siegeOpticalApproximation"] = (
        "Source color, alpha and angular opacity, depth fade approximated as 1, "
        "studio reflections replace the source matcap, no game shader parity"
    )

    material["alphaMode"] = "BLEND"
    material.pop("alphaCutoff", None)
    material["pbrMetallicRoughness"]["baseColorFactor"][3] = alpha