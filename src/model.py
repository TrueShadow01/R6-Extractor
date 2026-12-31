"""Composite model resolution and export"""

# Fucking miss ya N - S

from __future__ import annotations

import struct
import math
from collections import deque
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterable, Mapping

from PIL import Image

from src.skeleton import resolve_model_skeletons, source_head_bone_ids
from src.glass import prepare_intact_glass
from src.tint import bake_tinted_material
from src.gltf import (
    MaterialTextures,
    invert_gltf_matrix,
    invert_matrix,
    multiply_matrices,
    siege_to_gltf_matrix,
    transpose_matrix,
    write_gltf
)
from src.index import (
    AssetIndex,
    AssetRecord
)
from src.material import (
    MaterialTextureSet,
    NORMAL_ROLE,
    CURRENT_MESH,
    embedded_texture_uids,
    resolve_material_texture_sets,
    scan_nested_entries
)
from src.mesh import read_mesh_with_islands, MeshIsland, read_vertex_alpha
from src.parser import (
    map_archive,
    read_container
)
from src.texture import save_png

COMPILED_MESH_OBJ = 0xABEB2DFB

TEXTURE_TYPES = {
    0x13237FE9, # CompiledTextureMap
    0x9F492D22, # UltraResTexMap
    0x3876CCDF, # FutureResTexMap
    0x59CE4D13, # HiResTexMap
    0xF9C80707, # MedResTexMap
    0xD7B5C478, # LowResTexMap
}

BONE_RECORD_TAG = 0xF29B1C2A
BONE_RECORD_SIZE = 80

POSE_GROUP_TAG = 0x331B8903
POSE_TRANSFORM_TAG = 0xF7FBC4DB
POSE_ENTRY_PREFIX_SIZE = 9
POSE_TRANSFORM_SIZE = 45

FACE_LEFT_EYE = 0x22FE4DA9
FACE_RIGHT_EYE = 0xD8F170CA
FACE_LOWER_MOUTH = 0x29A684AC
FACE_UPPER_MOUTH = 0x4ED9C94E

HOST_HEAD_ROOT = 0x07C159A2

SHARED_FACE_BONES = {
    FACE_LEFT_EYE,
    FACE_RIGHT_EYE,
    FACE_LOWER_MOUTH,
    FACE_UPPER_MOUTH,
}

@dataclass(frozen=True)
class BoneTransform:
    bone_id: int
    translation: tuple[float, float, float]
    rotation: tuple[float, float, float, float]

@dataclass(frozen=True)
class MeshBinding:
    geometry_uid: int
    bone_ids: tuple[int, ...]
    inverse_bind_matrices: tuple[tuple[float, ...], ...]
    pose_transforms: tuple[BoneTransform, ...] = ()
    joint_node_matrices: tuple[tuple[float, ...], ...] = ()

def complete_mesh_binding(binding: MeshBinding, required_bone_count: int, palette_indices: Iterable[int]) -> MeshBinding:
    """Add identity joints for implicit slots declared by a mesh palette"""

    current_bone_count = len(binding.bone_ids)

    if required_bone_count <= current_bone_count:
        return binding

    missing_indices = set(range(current_bone_count, required_bone_count))

    if not missing_indices.issubset(set(palette_indices)):
        highest_joint = required_bone_count - 1

        raise ValueError(f"Geometry {binding.geometry_uid:016X} uses joint {highest_joint} but its binding contains only {current_bone_count} bones")

    identity = (
        1.0, 0.0, 0.0, 0.0,
        0.0, 1.0, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0,
        0.0, 0.0, 0.0, 1.0,
    )
    missing_count = required_bone_count - current_bone_count

    return replace(
        binding,
        bone_ids=(binding.bone_ids + (0xFFFFFFFF,) * missing_count),
        inverse_bind_matrices=(binding.inverse_bind_matrices + (identity,) * missing_count),
        joint_node_matrices=(binding.joint_node_matrices + (identity,) * missing_count if binding.joint_node_matrices else ())
    )

@dataclass(frozen=True)
class MeshPart:
    uid: int
    vertices: list[tuple[float, float, float]]
    uvs: list[tuple[float, float]]
    normals: list[tuple[float, float, float]]
    islands: tuple[MeshIsland, ...]
    tangents: tuple[tuple[float, float, float, float], ...] = ()
    joints: tuple[tuple[int, ...], ...] = ()
    weights: tuple[tuple[float, ...], ...] = ()
    binding: MeshBinding | None = None
    vertex_alpha: tuple[float, ...] = ()

@dataclass(frozen=True)
class ModelExportResult:
    model_uid: int
    part_count: int
    vertex_count: int
    triangle_count: int
    texture_count: int
    diffuse: str | None
    normal: str | None
    specular: str | None
    gltf_path: Path

def load_asset_payload(record: AssetRecord) -> bytes:
    """Load one asset without reading its complete archive"""

    with map_archive(record.archive) as data:
        return read_container(data, record.container_offset)

def _read_pose_transforms(blob: bytes, start: int) -> tuple[BoneTransform, ...]:
    """Read the first embedded bone pose group after a mesh binding"""

    group_marker = struct.pack("<I", POSE_GROUP_TAG)
    group_offset = blob.find(group_marker, start)

    if group_offset < 0:
        return ()

    if group_offset + 12 > len(blob):
        raise ValueError("Mesh pose group is truncated")

    pose_count = struct.unpack_from("<I", blob, group_offset + 8)[0]
    cursor = group_offset + 12
    transforms = []

    for pose_index in range(pose_count):
        tag_offset = cursor + POSE_ENTRY_PREFIX_SIZE
        record_end = tag_offset + 36

        if record_end > len(blob):
            raise ValueError(f"Mesh pose transform {pose_index} is truncated")

        (
            record_tag,
            bone_id,
            tx,
            ty,
            tz,
            qx,
            qy,
            qz,
            qw
        ) = struct.unpack_from("<II3f4f", blob, tag_offset)

        if record_tag != POSE_TRANSFORM_TAG:
            raise ValueError(f"Mesh pose transform {pose_index} has an invalid tag")

        transforms.append(
            BoneTransform(
                bone_id=bone_id,
                translation=(tx, ty, tz),
                rotation=(qx, qy, qz, qw)
            )
        )

        cursor += POSE_TRANSFORM_SIZE

    return tuple(transforms)

def read_mesh_bindings(payload: bytes) -> dict[int, MeshBinding]:
    """Read per geometry bone identifiers and inverse bind matrices"""

    bindings: dict[int, MeshBinding] = {}

    for entry in scan_nested_entries(payload):
        if entry.metadata.file_type != CURRENT_MESH:
            continue

        blob = payload[entry.data_offset:entry.end]

        if len(blob) < 20:
            raise ValueError(f"Mesh binding {entry.metadata.uid:016X} is truncated")

        embedded_type = struct.unpack_from("<I", blob, 0)[0]

        if embedded_type != CURRENT_MESH:
            raise ValueError(f"Mesh binding {entry.metadata.uid:016X} has an invalid type")

        bone_count = struct.unpack_from("<I", blob, 8)[0]
        records_end = 20 + bone_count * BONE_RECORD_SIZE

        # Siege places one separator byte between the bone table and UID
        geometry_offset = records_end + 1

        if geometry_offset +8 > len(blob):
            raise ValueError(f"Mesh binding {entry.metadata.uid:016X} has a truncated bone table")

        bone_ids = []
        inverse_bind_matrices = []

        for bone_index in range(bone_count):
            record_offset = 20 + bone_index * BONE_RECORD_SIZE
            record_tag, bone_id = struct.unpack_from("<II", blob, record_offset)

            if record_tag != BONE_RECORD_TAG:
                raise ValueError(f"Mesh binding {entry.metadata.uid:016X} bone {bone_index} has an invalid record tag")

            inverse_bind_matrix = struct.unpack_from("<16f", blob, record_offset + 8)

            bone_ids.append(bone_id)
            inverse_bind_matrices.append(inverse_bind_matrix)

        geometry_uid = struct.unpack_from("<Q", blob, geometry_offset)[0]
        pose_transforms = _read_pose_transforms(blob, geometry_offset + 8)

        if geometry_uid in bindings:
            raise ValueError(f"Geometry {geometry_uid:016X} has duplicate mesh bindings")

        bindings[geometry_uid] = MeshBinding(
            geometry_uid=geometry_uid,
            bone_ids=tuple(bone_ids),
            inverse_bind_matrices=tuple(inverse_bind_matrices),
            pose_transforms=pose_transforms
        )

    return bindings

def _gltf_multiply(left: tuple[float, ...], right: tuple[float, ...]) -> tuple[float, ...]:
    """Multiply two glTF column-major matrices"""

    return transpose_matrix(
        multiply_matrices(
            transpose_matrix(left),
            transpose_matrix(right)
        )
    )

def _pose_to_siege_matrix(transform: BoneTransform) -> tuple[float, ...]:
    """Build a Siege row-vector matrix from a translation and quaternion"""

    x, y, z, w = transform.rotation

    xx = x * x
    yy = y * y
    zz = z * z
    xy = x * y
    xz = x * z
    yz = y * z
    wx = w * x
    wy = w * y
    wz = w * z

    siege_row_matrix = (
        1.0 - 2.0 * (yy + zz),
        2.0 * (xy + wz),
        2.0 * (xz - wy),
        0.0,

        2.0 * (xy - wz),
        1.0 - 2.0 * (xx + zz),
        2.0 * (yz + wx),
        0.0,

        2.0 * (xz + wy),
        2.0 * (yz - wx),
        1.0 - 2.0 * (xx + yy),
        0.0,

        *transform.translation,
        1.0,
    )

    return siege_row_matrix

def _pose_to_gltf_matrix(transform: BoneTransform) -> tuple[float, ...]:
    return siege_to_gltf_matrix(_pose_to_siege_matrix(transform))

def _default_joint_node_matrices(binding: MeshBinding) -> tuple[tuple[float, ...], ...]:
    """Return explicit glTF joint matrices for one binding"""

    if binding.joint_node_matrices:
        return binding.joint_node_matrices

    return tuple(
        invert_gltf_matrix(siege_to_gltf_matrix(inverse_bind_matrix))
        for inverse_bind_matrix in binding.inverse_bind_matrices
    )

def align_holster_root(payload, offset, bindings, matrix):
    """Place a holster subtree in the matching body root's frame"""
    marker = struct.pack("<I", 0x7435F76B)
    seen = set()

    while True:
        if offset in seen or offset + 10 > len(payload):
            raise ValueError("Invalid holster root chain")
        seen.add(offset)

        kind = payload[offset + 8]
        if kind == 3:
            break
        if kind != 2 or offset + 18 > len(payload):
            raise ValueError("Invalid holster parent record")

        parent_uid = struct.unpack_from("<Q", payload, offset + 9)[0]
        signature = struct.pack("<Q", parent_uid) + marker
        parent = payload.find(signature)
        if parent < 0 or payload.find(signature, parent + 1) >= 0:
            raise ValueError("Missing or ambiguous holster parent node")
        offset = parent + 8

    root_id = struct.unpack_from("<I", payload, offset + 4)[0]
    hosts = [
        pose
        for uid, binding in bindings.items()
        if uid != 0x7B8293A4C
        for bone, pose in zip(binding.bone_ids, _default_joint_node_matrices(binding))
        if bone == root_id
    ]
    if not hosts:
        return matrix
    # Several meshes can share the same root. Only differing poses are ambiguous
    if any(not all(math.isfinite(value) for value in pose) or any(abs(a - b) > 1e-5 for a, b in zip(hosts[0], pose)) for pose in hosts):
        raise ValueError("Conflicting holster body root poses")

    if offset + 86 > len(payload) or payload[offset + 9] != 0:
        raise ValueError("Truncated holster root pose")

    tag, zero, pose_type = struct.unpack_from("<III", payload, offset + 10)
    if (tag & 0xFFFF0000) != 0xFBF80000 or zero or pose_type != 0x49BD46F3:
        raise ValueError("Unsupported holster root pose")

    values = struct.unpack_from("16f", payload, offset + 22)
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Non-finite holster root pose")
    if values[3] != 0.0 or values[11] != 0.0:
        raise ValueError("Unsupported holster root pose layout")
    if abs(sum(value * value for value in values[4:8]) - 1.0) > 0.001:
        raise ValueError("Invalid holster root quaternion")

    root = _pose_to_gltf_matrix(BoneTransform(root_id, values[:3], values[4:8]))
    correction = _gltf_multiply(hosts[0], invert_gltf_matrix(root))
    return _gltf_multiply(correction, matrix)

def resolve_holster_binding(payload, bindings):
    """Place the shared holster using its package-owned skeleton pose"""
    from src.skeleton import read_skeleton_parents

    geometry_uid = 0x7B8293A4C
    bone_id = 0x8E904DC4
    binding = bindings.get(geometry_uid)
    if binding is None or binding.joint_node_matrices:
        return bindings
    if binding.bone_ids != (bone_id,):
        raise ValueError("Unexpected shared holster binding")

    graphs = read_skeleton_parents(payload)
    if not any(bone_id in graph for graph in graphs):
        raise ValueError("Shared holster has no package-owned skeleton")

    signature = struct.pack("<II", 0x7435F76B, bone_id)
    cursor = 0
    matrices = []

    while True:
        offset = payload.find(signature, cursor)
        if offset < 0:
            break
        cursor = offset + 1

        if offset + 94 > len(payload):
            continue
        if payload[offset + 8] != 2 or payload[offset + 17] != 0:
            continue

        marker, zero, kind = struct.unpack_from("<III", payload, offset + 18)
        if (marker & 0xFFFF0000) != 0xFBF80000 or zero or kind != 0x49BD46F3:
            continue

        values = struct.unpack_from("<16f", payload, offset + 30)
        if not all(math.isfinite(value) for value in values):
            raise ValueError("Non-finite holster pose")
        if values[3] != 0.0 or values[11] != 0.0:
            raise ValueError("Unsupported holster pose layout")

        rotation = values[4:8]
        if abs(sum(value * value for value in rotation) - 1.0) > 0.001:
            raise ValueError("Invalid holster quaternion")

        matrix = _pose_to_gltf_matrix(BoneTransform(bone_id, values[:3], rotation))
        matrices.append(align_holster_root(payload, offset, bindings, matrix))

    if not matrices:
        raise ValueError("Missing shared holster pose")
    if any(max(abs(a - b) for a, b in zip(matrices[0], other)) > 1e-4 for other in matrices[1:]):
        raise ValueError("Conflicting shared holster poses")

    resolved = dict(bindings)
    resolved[geometry_uid] = replace(binding, joint_node_matrices=(matrices[0],))
    return resolved

def resolve_static_attachment_bindings(payload, bindings):
    """Place single-bone attachments using their embedded global pose"""

    resolved = dict(bindings)
    skeleton_type = 0x74EC82B7

    for entry in scan_nested_entries(payload):
        if entry.metadata.file_type != CURRENT_MESH:
            continue

        blob = payload[entry.data_offset:entry.end]
        if len(blob) < 109 or struct.unpack_from("<I", blob, 8)[0] != 1:
            continue

        geometry_uid = struct.unpack_from("<Q", blob, 101)[0]
        binding = bindings.get(geometry_uid)
        if binding is None or len(binding.bone_ids) != 1:
            continue
        if binding.joint_node_matrices:
            continue

        # IQ's display overlay already shares the hinged screen's bind frame
        if geometry_uid == 0x00000053328BB994:
            host = bindings.get(0x000000053984ECD5)
            if binding.bone_ids != (0xA4488574,) or host is None or host.bone_ids != (0xA4488574, 0xB6C65665) or not all(math.isfinite(a) and math.isfinite(b) and abs(a - b) <= 1e-5 for a, b in zip(_default_joint_node_matrices(binding)[0], _default_joint_node_matrices(host)[0])):
                raise ValueError("IQ display attachment bind frame changed")
            continue

        skeleton_starts = []
        for offset in range(len(blob) - 24):
            length, container = struct.unpack_from("<HH", blob, offset)
            data_start = offset + 20 + length
            if container != 2 or length > 4096 or data_start + 4 > len(blob):
                continue

            if struct.unpack_from("<I", blob, offset + 8 + length)[0] == skeleton_type == struct.unpack_from("<I", blob, data_start)[0]:
                skeleton_starts.append(data_start)

        if not skeleton_starts:
            continue
        if len(skeleton_starts) != 1:
            raise ValueError("Ambiguous attachment skeleton")

        bone_id = binding.bone_ids[0]
        signature = struct.pack("<II", 0x7435F76B, bone_id)
        cursor = skeleton_starts[0] + 4
        poses = []

        while True:
            offset = blob.find(signature, cursor)
            if offset < 0:
                break

            cursor = offset + 1

            if offset + 94 > len(blob):
                continue
            if blob[offset + 8] != 2 or blob[offset + 17] != 0:
                continue

            marker, zero, kind = struct.unpack_from("<III", blob, offset + 18)
            if (marker & 0xFFFF0000) != 0xFBF80000 or zero or kind != 0x49BD46F3:
                continue

            values = struct.unpack_from("<16f", blob, offset + 30)
            if not all(math.isfinite(v) for v in values):
                raise ValueError("Non-finite attachment pose")
            if values[3] != 0.0 or values[11] != 0.0:
                raise ValueError("Unexpected attachment pose layout")

            rotation = values[4:8]
            if abs(sum(v * v for v in rotation) - 1.0) > 0.001:
                raise ValueError("Invalid attachment quaternion")

            matrix = _pose_to_gltf_matrix(BoneTransform(bone_id, values[:3], rotation))
            poses.append(align_holster_root(payload, entry.data_offset + offset, bindings, matrix))

        if len(poses) > 1:
            raise ValueError("Ambiguous attachment bone pose")

        if poses:
            resolved[geometry_uid] = replace(binding, joint_node_matrices=(poses[0],))
    return resolve_doc_stim_binding(payload, resolve_holster_binding(payload, resolved),)

def resolve_doc_stim_binding(payload, bindings):
    """Place inspected gadget ammunition using its package-owned skeleton"""
    from src.skeleton import read_skeleton_parents

    root_id = 0xB6C65665
    attachments = (
        # Mozzie loaded round, using its recorded source skeleton pose
        (0x278FADDBAE, 0x278FADDBCA, 0x50693F0B, (root_id,)),
        # Guest geometry, host geometry, bone, expected parent chain
        (0x053984EC3C, 0x053984ECF8, 0x857FE71D, (0x80643B9A, root_id)),
        (0x0522EE352F, 0x0522EE352E, 0x857FE71D, (root_id,)),
        (0x053984EC3C, 0x0E6DD56BED, 0x857FE71D, (root_id,)),
        (0x4164448959, 0x3F6D411222, 0x1F343CDB, (root_id,)),
        (0x690524BB81, 0x6885BA73FA, 0x2F83C15C, (0x05C98727, 0x3077B0AA, root_id)),
        (0x690524BB88, 0x6885BA73FA, 0xB68A90E6, (0x05C98727, 0x3077B0AA, root_id)),
    )
    resolved = dict(bindings)
    graphs = None

    for geometry_uid, host_uid, bone_id, parents in attachments:
        binding = bindings.get(geometry_uid)
        host = bindings.get(host_uid)
        if binding is None or host is None or binding.joint_node_matrices:
            continue
        if binding.bone_ids != (bone_id,) or root_id not in host.bone_ids:
            raise ValueError("Gadget projectile attachment binding changed")

        if graphs is None:
            graphs = read_skeleton_parents(payload)
        chain = (bone_id, *parents)
        matches = [
            graph for graph in graphs
            if root_id in graph and graph[root_id] is None
            and all(graph.get(child) == parent for child, parent in zip(chain, chain[1:]))
        ]
        if len(matches) != 1:
            raise ValueError("Gadget projectile skeleton attachment changed")

        signature = struct.pack("<II", 0x7435F76B, bone_id)
        offset = payload.find(signature)
        if offset < 0 or payload.find(signature, offset + 1) >= 0:
            raise ValueError("Missing or ambiguous gadget projectile pose")
        if offset + 94 > len(payload):
            raise ValueError("Truncated gadget projectile pose")
        if payload[offset + 8] != 2 or payload[offset + 17] != 0:
            raise ValueError("Unsupported gadget projectile parent record")

        marker, zero, kind = struct.unpack_from("<III", payload, offset + 18)
        if (marker & 0xFFFF0000) != 0xFBF80000 or zero or kind != 0x49BD46F3:
            raise ValueError("Unsupported gadget projectile pose layout")

        values = struct.unpack_from("<16f", payload, offset + 30)
        if not all(math.isfinite(value) for value in values) or values[3] != 0.0 or values[11] != 0.0 or abs(sum(value * value for value in values[4:8]) - 1.0) > 0.001:
            raise ValueError("Invalid gadget projectile skeleton transform")

        matrix = _pose_to_gltf_matrix(BoneTransform(bone_id, values[:3], values[4:8]))
        matrix = align_holster_root(payload, offset, bindings, matrix)
        resolved[geometry_uid] = replace(binding, joint_node_matrices=(matrix,))
    return resolved

def resolve_fitted_head_frames(bindings):
    """Align fitted head parts using their source bind frames"""
    resolved = dict(bindings)

    for guest_id, host_id, count, fitted_shoulders, frame_tolerance in (
        (0x5978C88BFD, 0x5978C88BF6, 47, {0x416FDA92, 0xF9872CD6}, 1e-4),
        (0x62FFE76CD8, 0x62FFE76CBD, 80, set(), 1e-4),
        # IQ: source bind frames agree within 0.26mm
        (0x9D00E171B, 0x9D00E170A, 22, set(), 3e-4)
    ):
        guest = resolved.get(guest_id)
        host = resolved.get(host_id)

        if guest is None or host is None or guest.joint_node_matrices:
            continue

        matrices = _default_joint_node_matrices(guest)
        own = dict(zip(guest.bone_ids, matrices))
        reference = dict(zip(
            host.bone_ids,
            _default_joint_node_matrices(host)
        ))
        common = own.keys() & reference.keys()

        if HOST_HEAD_ROOT not in common or len(common) != count:
            raise ValueError("Head attachment source bindings changed")

        correction = _gltf_multiply(reference[HOST_HEAD_ROOT], invert_gltf_matrix(own[HOST_HEAD_ROOT]))

        for uid in common:
            delta = _gltf_multiply(reference[uid], invert_gltf_matrix(own[uid]))

            if uid in fitted_shoulders:
                basis_error = max(
                    abs(correction[i] - delta[i])
                    for i in range(16)
                    if i not in (12, 13, 14)
                )
                position_error = sum(
                    (correction[i] - delta[i]) ** 2
                    for i in (12, 13, 14)
                ) ** 0.5
                matches = (
                    basis_error <= 1e-4
                    and position_error <= 0.011
                )
            else:
                matches = max(
                    abs(a - b)
                    for a, b in zip(correction, delta)
                ) <= frame_tolerance

            if not matches:
                raise ValueError("Head attachment source frames disagree")

        resolved[guest_id] = replace(
            guest,
            joint_node_matrices=tuple(
                _gltf_multiply(correction, matrix)
                for matrix in matrices
            )
        )

    return resolved

def is_auxiliary_only_model(payload):
    from src.metadata import InvalidFileMetadata, parse_file_metadata

    try:
        metadata = parse_file_metadata(payload)
        data = payload[metadata.data_offset:]

        if metadata.file_type != 0x3A072DC1 or len(data) < 318:
            return False
        if struct.unpack_from("<II", data, 0) != (0x3A072DC1, 1):
            return False
        if struct.unpack_from("<III", data, 176) != (1, 0x2CECF817, 0x978E10DA):
            return False
        if struct.unpack_from("<III", data, 236) != (1, 1, 0x978E10DA):
            return False
        if any(struct.unpack_from("<Q", data, offset)[0] != metadata.uid for offset in (220, 281)):
            return False

        child = parse_file_metadata(data[294:])
        if child.file_type != 0x978E10DA or child.uid == 0:
            return False
        if struct.unpack_from("<Q", data, 256)[0] != child.uid:
            return False

        start = 294 + child.data_offset
        if data[start:start + 4] != struct.pack("<I", child.file_type):
            return False

        return not scan_nested_entries(payload)
    except (InvalidFileMetadata, struct.error):
        return False

def operator_model_jobs(operator, database):
    """Exclude verified nonvisual entries from export and preview"""
    from src.database import load_asset_index
    from src.depgraph import load_depgraph
    from src.metadata import parse_file_metadata
    from src.environment import EnvironmentAsset
    from src.gadgets import Gadget

    if isinstance(operator, EnvironmentAsset):
        return [("environment", operator.uid)]

    parts = (("gadget", operator),) if isinstance(operator, Gadget) else (
        ("body", operator.body), ("head", operator.head),
    )

    for label, part in parts:
        if not part.model_groups or not part.model_groups[0]:
            raise ValueError(f"No primary {label} models for {operator.name}")

    uids = {
        uid
        for _, part in parts
        for uid in part.model_groups[0]
    }
    index = load_asset_index(database, uids)
    graphs = {}
    jobs = []

    for label, part in parts:
        start = len(jobs)

        for uid in dict.fromkeys(part.model_groups[0]):
            record = index.primary(uid)
            if record is None:
                raise ValueError(f"Model {uid:016X} is absent from the asset index")

            payload = load_asset_payload(record)
            if parse_file_metadata(payload).uid != uid:
                raise ValueError(f"Stale asset index for {record.archive.name}, rebuild the index")

            if is_auxiliary_only_model(payload):
                path = record.archive.with_suffix(".depgraphbin")
                if path not in graphs:
                    graphs[path] = load_depgraph(path)

                if graphs[path].get(uid):
                    raise ValueError(f"Auxiliary model {uid:016X} unexpectedly has dependencies")

                print(f"Ignoring nonvisual auxiliary model {uid:016X}", flush=True)
                continue
            jobs.append((label, uid))
        if len(jobs) == start:
            raise ValueError(f"No renderable {label} models for {operator.name}")
    return jobs

def resolve_attachment_frames(bindings: Mapping[int, MeshBinding]) -> dict[int, MeshBinding]:
    """Align attachment axis conventions using matching source bind bones"""

    resolved = dict(bindings)
    tolerance = 1e-4
    identity = tuple(1.0 if index % 5 == 0 else 0.0 for index in range(16))

    def agrees(left, right):
        return all(abs(a - b) <= tolerance for a, b in zip(left, right))

    for binding in bindings.values():
        if binding.joint_node_matrices:
            continue

        matrices = _default_joint_node_matrices(binding)
        own = dict(zip(binding.bone_ids, matrices))
        corrections = []

        for host in bindings.values():
            if len(host.bone_ids) <= len(binding.bone_ids):
                continue

            host_matrices = dict(zip(host.bone_ids, _default_joint_node_matrices(host)))
            common = own.keys() & host_matrices.keys()
            if len(common) < 3:
                continue

            anchor = HOST_HEAD_ROOT if HOST_HEAD_ROOT in common else min(common)
            delta = _gltf_multiply(host_matrices[anchor], invert_gltf_matrix(own[anchor]))
            if not all(agrees(delta, _gltf_multiply(host_matrices[bone_id], invert_gltf_matrix(own[bone_id]))) for bone_id in common):
                continue

            # Accept only axis swaps and sign changes that preserve attachment offsets
            basis = tuple(float(round(value)) for value in delta)
            if not agrees(delta, basis):
                continue
            if basis[12:15] != (0.0, 0.0, 0.0) or basis[15] != 1.0:
                continue
            if any(basis[index] != 0.0 for index in (3, 7, 11)):
                continue
            if any(sum(abs(basis[column * 4 + row]) for column in range(3)) != 1.0 for row in range(3)) or any(sum(abs(basis[column * 4 + row]) for row in range(3)) != 1.0 for column in range(3)):
                continue

            if not agrees(delta, identity):
                corrections.append(delta)

        if corrections and all(agrees(corrections[0], delta) for delta in corrections[1:]):
            resolved[binding.geometry_uid] = replace(binding, joint_node_matrices=tuple(_gltf_multiply(corrections[0], matrix) for matrix in matrices))

    # Align Tachanka's head to the helmet only if all 16 shared bones agree
    head = resolved.get(0x9D00E00C7)
    helmet = resolved.get(0x9D00E00BB)

    if head is not None and helmet is not None and not head.joint_node_matrices:
        head_matrices = _default_joint_node_matrices(head)
        helmet_matrices = _default_joint_node_matrices(helmet)

        head_by_bone = dict(zip(head.bone_ids, head_matrices))
        helmet_by_bone = dict(zip(helmet.bone_ids, helmet_matrices))
        common = head_by_bone.keys() & helmet_by_bone.keys()

        if HOST_HEAD_ROOT in common and len(common) == 16:
            correction = _gltf_multiply(helmet_by_bone[HOST_HEAD_ROOT], invert_gltf_matrix(head_by_bone[HOST_HEAD_ROOT]))

            if all(agrees(correction, _gltf_multiply(helmet_by_bone[bone_id], invert_gltf_matrix(head_by_bone[bone_id]))) for bone_id in common):
                resolved[head.geometry_uid] = replace(
                    head,
                    joint_node_matrices=tuple(_gltf_multiply(correction, matrix) for matrix in head_matrices)
                )

    return resolve_fitted_head_frames(resolved)

def resolve_static_face_bindings(bindings: Mapping[int, MeshBinding], payload: bytes | None = None) -> dict[int, MeshBinding]:
    """Apply the package's neutral pose to its shared facial geometry"""

    resolved = dict(bindings)

    shared = next(
        (
            binding
            for binding in bindings.values()
            if SHARED_FACE_BONES.issubset(binding.bone_ids)
        ),
        None
    )

    if shared is None:
        return resolved

    # neutral face pose can be stored on a head accessory or at package level
    groups = {
        binding.pose_transforms
        for binding in bindings.values()
        if binding.pose_transforms
        and SHARED_FACE_BONES.issubset(transform.bone_id for transform in binding.pose_transforms)
    }

    if not groups and payload is not None:
        signature = struct.pack("<II", POSE_GROUP_TAG, 0xFFB49035)
        cursor = 0

        while True:
            offset = payload.find(signature, cursor)

            if offset < 0:
                break

            cursor = offset + len(signature)
            transforms = _read_pose_transforms(payload, offset)

            if transforms and transforms[0].bone_id in (0x40CDE165, 0x590C11F4) and SHARED_FACE_BONES.issubset(transform.bone_id for transform in transforms):
                groups.add(transforms)

    if len(groups) != 1:
        return resolved

    transforms = next(iter(groups))
    pose_by_bone = {
        transform.bone_id: transform
        for transform in transforms
    }

    if len(pose_by_bone) != len(transforms):
        return resolved

    candidates = [
        binding
        for binding in bindings.values()
        if HOST_HEAD_ROOT in binding.bone_ids
    ]

    scores = [
        len(pose_by_bone.keys() & set(binding.bone_ids))
        for binding in candidates
    ]
    if not scores:
        return resolved

    best = [
        binding
        for binding, score in zip(candidates, scores)
        if score == max(scores)
    ]
    # N you are gonna tell your family, what you told me, personally, promise me that - S
    roots = [
        _default_joint_node_matrices(binding)[
            binding.bone_ids.index(HOST_HEAD_ROOT)
        ]
        for binding in best
    ]

    # Equal scores are safe only when the candidate head frames agree
    if any(
        max(abs(a - b) for a, b in zip(roots[0], root)) > 1e-4
        for root in roots[1:]
    ):
        return resolved

    root_matrix = roots[0]
    face_matrices = list(_default_joint_node_matrices(shared))

    if transforms[0].bone_id == 0x40CDE165:
        root_matrix = _gltf_multiply(root_matrix, _pose_to_gltf_matrix(transforms[0]))

    for face_bone in FACE_LEFT_EYE, FACE_RIGHT_EYE:
        face_index = shared.bone_ids.index(face_bone)

        target = _gltf_multiply(root_matrix, _pose_to_gltf_matrix(pose_by_bone[face_bone]))

        # Static neutral gaze: retain the shader eye's bind orientation
        # while placing its pivot at the operator-specific position
        neutral = list(face_matrices[face_index])
        neutral[12:15] = target[12:15]
        face_matrices[face_index] = tuple(neutral)

    if len(shared.bone_ids) != len(SHARED_FACE_BONES):
        # Rigs with extra mouth joints only need the eye correction here
        resolved[shared.geometry_uid] = replace(shared, joint_node_matrices=tuple(face_matrices))
        return resolved

    upper_mouth_index = shared.bone_ids.index(FACE_UPPER_MOUTH)

    upper_mouth_target = _gltf_multiply(root_matrix, _pose_to_gltf_matrix(pose_by_bone[FACE_UPPER_MOUTH]))

    upper_mouth_matrix = face_matrices[upper_mouth_index]

    mouth_delta = tuple(
        upper_mouth_target[index] - upper_mouth_matrix[index]
        for index in (12, 13, 14)
    )

    # Both facial mouth joints influence shared vertices
    # Moving them by different amounts stretches the teeth, gums and tongue
    for bone_id in FACE_LOWER_MOUTH, FACE_UPPER_MOUTH:
        bone_index = shared.bone_ids.index(bone_id)
        matrix = list(face_matrices[bone_index])

        for matrix_index, amount in zip((12, 13, 14), mouth_delta):
            matrix[matrix_index] += amount

        face_matrices[bone_index] = tuple(matrix)

    resolved[shared.geometry_uid] = replace(
        shared,
        joint_node_matrices=tuple(face_matrices)
    )

    return resolved

def resolve_direct_texture_uids(model_uid: int, index: AssetIndex) -> tuple[int, ...]:
    """Read texture UIDs embedded directly in a model package"""

    record = index.primary(model_uid)

    if record is None:
        return ()

    return embedded_texture_uids(load_asset_payload(record))

def resolve_dependency_uids(model_uid: int, children: Mapping[int, Iterable[int]]) -> tuple[int, ...]:
    """Return the model UID and every recursively reachable child UID"""

    seen: set[int] = set()
    queue = deque([model_uid])

    while queue:
        uid = queue.popleft()

        if uid in seen:
            continue

        seen.add(uid)
        queue.extend(children.get(uid, ()))

    return tuple(sorted(seen))

def resolve_texture_uids(model_uid: int, children: Mapping[int, Iterable[int]], index: AssetIndex) -> tuple[int, ...]:
    """Collect indexed texture assets from the depgraph and model package"""

    candidate_uids = set(resolve_dependency_uids(model_uid, children))

    candidate_uids.update(resolve_direct_texture_uids(model_uid, index))

    textures = {
        uid
        for uid in candidate_uids
        if (record := index.primary(uid)) is not None and record.file_type in TEXTURE_TYPES
    }

    return tuple(sorted(textures))

def resolve_geometry_records(model_uid: int, children: Mapping[int, Iterable[int]], index: AssetIndex) -> tuple[AssetRecord, ...]:
    """Return every direct compiled-geometry child of a model"""

    records: list[AssetRecord] = []
    seen: set[int] = set()

    for child_uid in children.get(model_uid, ()):
        if child_uid in seen:
            continue

        seen.add(child_uid)
        record = index.primary(child_uid)

        if (record is not None and record.file_type == COMPILED_MESH_OBJ):
            records.append(record)

    if not records:
        raise ValueError(f"No CompiledMeshObject children found for model {model_uid:016X}")

    return tuple(sorted(records, key=lambda record: record.uid))

def decode_mesh_parts(records: Iterable[AssetRecord], bindings: Mapping[int, MeshBinding] | None = None) -> tuple[MeshPart, ...]:
    parts: list[MeshPart] = []
    bindings = bindings or {}

    for record in records:
        payload = load_asset_payload(record)

        (
            vertices,
            uvs,
            normals,
            tangents,
            joints,
            weights,
            islands
        ) = read_mesh_with_islands(payload)

        binding = bindings.get(record.uid) if joints else None

        if binding is not None and joints:
            used_joint_indices = [
                joint
                for joint_values, weight_values in zip(joints, weights)
                for joint, weight in zip(joint_values, weight_values)
                if weight > 0.0
            ]

            highest_joint = max(used_joint_indices, default=-1)
            palette_indices = {
                joint
                for island in islands
                for joint in island.bone_palette
            }

            binding = complete_mesh_binding(binding, highest_joint + 1, palette_indices)

        if len(uvs) != len(vertices):
            raise ValueError(f"Geometry {record.uid:016X} has {len(vertices)} vertices but {len(uvs)} UV coordinates")

        invalid_uvs = sum(not all(math.isfinite(component) for component in uv) for uv in uvs)
        if invalid_uvs:
            # Preserve the mesh and valid UV components. Replace only non-finite values
            uvs = [
                tuple(component if math.isfinite(component) else 0.0 for component in uv)
                for uv in uvs
            ]
            print(
                f"WARNING: Geometry {record.uid:016X}: replaced non-finite UV components with 0 in {invalid_uvs} vertices. "
                "Texture Placement on affected faces is approximate.",
                flush=True
            )

        if len(normals) != len(vertices):
            raise ValueError(f"Geometry {record.uid:016X} has {len(vertices)} vertices but {len(normals)} normals")

        if len(tangents) != len(vertices):
            raise ValueError(f"Geometry {record.uid:016X} has {len(vertices)} vertices but {len(tangents)} tangents")

        parts.append(
            MeshPart(
                uid=record.uid,
                vertices=vertices,
                uvs=uvs,
                normals=normals,
                islands=islands,
                tangents=tangents,
                joints=joints,
                weights=weights,
                binding=binding,
                vertex_alpha=read_vertex_alpha(payload)
            )
        )

    return tuple(parts)

def is_blank_texture(path: Path) -> bool:
    with Image.open(path) as source:
        preview = source.convert("RGB").resize((16, 16))
        extrema= preview.getextrema()

    return all(maximum < 8 for _, maximum in extrema)

def decode_model_textures(texture_uids: Iterable[int], index: AssetIndex, output_directory: Path) -> tuple[list[tuple[int, int, str]], str | None, str | None, str | None]:
    decoded: list[tuple[int, int, str]] = []

    for texture_uid in texture_uids:
        record = index.primary(texture_uid)
        if record is None:
            continue

        filename = f"{texture_uid:016X}.png"
        path = output_directory / filename

        try:
            payload = load_asset_payload(record)
            width, height, _, texture_type = (save_png(path, payload))

            decoded.append(
                (
                    width * height,
                    texture_type,
                    filename
                )
            )
        except ValueError:
            # streamed, partial or unsupported texture tier
            continue

    diffuse = None
    normal = None
    specular = None

    for _, texture_type, filename in sorted(decoded, key=lambda item: item[0], reverse=True):
        path = output_directory / filename

        if (texture_type == 0 and diffuse is None and not is_blank_texture(path)):
            diffuse = filename
        elif (texture_type == 1 and normal is None):
            normal = filename
        elif (texture_type == 2 and specular is None):
            specular = filename

    return decoded, diffuse, normal, specular

def resolve_export_material_textures(texture_sets: Iterable[MaterialTextureSet], decoded_textures: Iterable[tuple[int, int, str]]) -> tuple[MaterialTextures, ...]:
    """Choose the largest decoded texture tier for each material role"""

    decoded_by_uid: dict[int, tuple[int, str]] = {}

    for area, _, filename in decoded_textures:
        try:
            uid = int(Path(filename).stem, 16)
        except ValueError:
            continue

        current = decoded_by_uid.get(uid)

        if current is None or area > current[0]:
            decoded_by_uid[uid] = (area, filename)

    def choose(candidates: Iterable[int]) -> str | None:
        matches = [
            decoded_by_uid[uid]
            for uid in candidates
            if uid in decoded_by_uid
        ]

        if not matches:
            return None

        return max(matches, key=lambda item: item[0])[1]

    def resolve(texture_set: MaterialTextureSet) -> MaterialTextures:
        detail_normals = []

        for selector in texture_set.selectors:
            if selector.source != "detail" or selector.role != NORMAL_ROLE:
                continue

            filename = choose(selector.texture_uids)

            if filename is not None and filename not in detail_normals:
                detail_normals.append(filename)

        shader_candidates: dict[str, list[int]] = {}

        for selector in texture_set.selectors:
            if selector.source != "shader" or selector.shader_binding is None:
                continue

            shader_candidates.setdefault(selector.shader_binding, []).extend(selector.texture_uids)

        shader_textures = []

        for binding in sorted(shader_candidates):
            filename = choose(shader_candidates[binding])

            if filename is not None:
                shader_textures.append((binding, filename))

        return MaterialTextures(
            diffuse=choose(texture_set.diffuse_uids),
            normal=choose(texture_set.normal_uids),
            specular=choose(texture_set.specular_uids),
            mask=choose(texture_set.mask_uids),
            solid_color=texture_set.solid_color,
            detail_normals=tuple(detail_normals),
            shader_textures=tuple(shader_textures),
            shader_uid=texture_set.shader_uid,
            material_uid=texture_set.material_uid,
            shader_uniforms=tuple(
                (uniform.name, uniform.values)
                for uniform in texture_set.shader_uniforms
            ),
        )

    return tuple(
        resolve(texture_set)
        for texture_set in texture_sets
    )

def read_gadget_animation_endpoint(payload, clip_uid, allow_event=False):
    """Read the final skeletal samples of the inspected gadget clips"""
    signature = struct.pack("<IQI", 0x952027C1, clip_uid, 0x952027C1)
    offset = payload.find(signature)
    if offset < 0 or payload.find(signature, offset + 1) >= 0:
        raise ValueError("Missing or ambiguous gadget animation")

    marker = struct.pack("<I", 0x7A685EF7)
    first = payload.find(marker, offset + 12)
    if first < offset + 24:
        raise ValueError("Missing gadget animation channel directory")

    count = struct.unpack_from("<I", payload, first - 12)[0]
    if not 1 <= count <= 256:
        raise ValueError("Invalid gadget animation channel count")

    bones = []
    for index in range(count):
        entry = first + index * 17
        if entry + 17 > len(payload) or payload[entry:entry + 4] != marker:
            raise ValueError("Gadget animation channel directory changed")
        bones.append(struct.unpack_from("<I", payload, entry + 4)[0])

    cursor = first + (count - 1) * 17 + 60
    channels = {}
    for track_index, bone in enumerate(bones):
        if cursor + 13 > len(payload):
            raise ValueError("Truncated gadget animation track")
        if struct.unpack_from("<I", payload, cursor - 4)[0] != track_index:
            raise ValueError("Gadget animation track index changed")
        kind = payload[cursor]
        size, frames, keys = struct.unpack_from("<III", payload, cursor + 1)

        if clip_uid in (0x10B3D0958, 0x26359C2FDF) and bone == 0xFFFFFFD0:
            if track_index != len(bones) - 1 or (kind, size, frames, keys) != (15, 7, 2, 2):
                raise ValueError("Gadget endpoint event layout changed")
            break

        # Zero ends with a gameplay event channel not a skeletal transform
        if allow_event and bone == 0xFFFFFFD0 and kind == 15 and track_index == len(bones) - 1:
            if (size, frames, keys) != (13, 5, 5):
                raise ValueError("Zero animation event layout changed")
            break

        if clip_uid == 0x3DC5E15D8E and bone == 0xFFFFFFC0 and kind == 36 and track_index == len(bones) - 1:
            if (size, frames, keys) != (24, 2, 2) or cursor + 29 > len(payload):
                raise ValueError("Ace animation control channel changed")
            break

        if kind not in (2, 5) or not 1 <= keys <= frames <= 65535:
            raise ValueError("Unsupported gadget animation track")
        width = 4 if kind == 2 else 3
        indexed = 1 < keys < frames
        index_bytes = frames if indexed else 0
        alignment = 16 if kind == 2 else 4
        expected_size = (
            16
            + (((frames + alignment - 1) & -alignment) if indexed else 0)
            + keys * width * 4
        )
        if size != expected_size or (indexed and keys > 256):
            raise ValueError("Unsupported gadget animation track encoding")

        values_start = cursor + 13 + index_bytes
        end = values_start + keys * width * 4
        if end > len(payload):
            raise ValueError("Truncated gadget animation samples")
        key = payload[cursor + 13 + frames - 1] if indexed else keys - 1
        if key >= keys:
            raise ValueError("Invalid gadget animation key index")

        values = struct.unpack_from(
            "<" + str(width) + "f",
            payload,
            values_start + key * width * 4
        )
        if not all(math.isfinite(x) for x in values) or (kind == 2 and abs(sum(x * x for x in values) - 1.0) > 0.001):
            raise ValueError("Invalid gadget animation endpoint")
        if kind in channels.setdefault(bone, {}):
            raise ValueError("Duplicate gadget animation bone channel")

        channels[bone][kind] = values
        cursor = end + 4
    return channels

@dataclass(frozen=True)
class _GadgetPose:
    clip_uid: int
    geometry_uids: tuple[int, ...]
    allow_event: bool = False
    allow_source_root: bool = False
    display_upright: bool = False

_GADGET_POSES = {
    0x23D027E29C: _GadgetPose(0x26359C2FDF, (0x21A362D419,)), # Nomad's Airjab deployment
    0x10B3D0958: _GadgetPose(0x10B3D0958, (0x51190D3C8,)), # Open defuser
    0x510F6B21D: _GadgetPose(0x4DDA375, (0x510F6B21D,), allow_source_root=True, display_upright=True,), # Single wooden doorway
    0x3B6B1B84DD: _GadgetPose(0x3DC5E15D8E, (0x3D9BF49AF8,)), # Ace, unfolded
    0x40705E87F8: _GadgetPose(0x42ED5203F2, (0x3D9BF75BAC,), allow_event=True), # Zero
    0x27EFAE1DD9: _GadgetPose(0x28A87C1A0F, (0x23AEC3C7AD,), allow_source_root=True), # Gridlock
    0x2E78D1D7D0: _GadgetPose(0xCFD4AB08, (0x53984ECCB, 0x7FE537C85)), # Montagne, retracted
    0x6175F5EF50: _GadgetPose(0x6191BBAF54, (0x6146089EDC,), display_upright=True), # Rauora, single
    0x6175F5EF52: _GadgetPose(0x6191BB24AF, (0x6146089EDC,), display_upright=True), # Rauora, double
}

def _read_skeleton_pose(payload: bytes, bone: int, *, is_root: bool) -> BoneTransform:
    """Read the unique world pose stored in a source skeleton node"""

    kind = 3 if is_root else 2
    signature = struct.pack("<IIB", 0x7435F76B, bone, kind)
    offset = payload.find(signature)

    if offset < 0 or payload.find(signature, offset + 1) >= 0:
        raise ValueError(f"Missing or ambiguous skeleton bone {bone:08X}")

    pose_offset = offset + (22 if is_root else 30)

    if pose_offset + 64 > len(payload):
        raise ValueError(f"Truncated skeleton pose for {bone:08X}")

    tag, reserved, pose_type = struct.unpack_from("<III", payload, pose_offset - 12)

    if (tag & 0xFFFF0000) != 0xFBF80000 or reserved != 0 or pose_type != 0x49BD46F3:
        raise ValueError(f"Unsupported skeleton pose for {bone:08X}")

    values = struct.unpack_from("<16f", payload, pose_offset)
    rotation = values[4:8]

    if not all(math.isfinite(v) for v in values) or abs(sum(q * q for q in rotation) - 1.0) > 0.001:
        raise ValueError(f"Invalid skeleton pose for {bone:08X}")

    return BoneTransform(bone, values[:3], rotation)

def _read_gadget_bone_matrix(payload: bytes, bone: int, *, is_root: bool) -> tuple[float, ...]:
    return _pose_to_gltf_matrix(_read_skeleton_pose(payload, bone, is_root=is_root))

def _gadget_local_pose(graph, source, channels):
    local = {}
    for bone, parent in graph.items():
        matrix = source[bone]
        if parent is not None:
            matrix = _gltf_multiply(invert_gltf_matrix(source[parent]), matrix)

        channel = channels.get(bone, {})
        if 2 in channel:
            # rotation keys use Siege coordinates including their translation
            translation = channel.get(5, (matrix[12], -matrix[14], matrix[13]))
            matrix = _pose_to_gltf_matrix(BoneTransform(bone, translation, channel[2]))
        elif 5 in channel:
            x, y, z = channel[5]
            matrix = (*matrix[:12], x, z, -y, 1.0)
        local[bone] = matrix
    return local

def _apply_gadget_world_pose(bindings, graph, local, align):
    world = {}
    visiting = set()

    def compose(bone):
        if bone in world:
            return world[bone]
        if bone in visiting:
            raise ValueError("Cyclic gadget state skeleton")

        visiting.add(bone)
        parent = graph[bone]
        matrix = local[bone]
        if parent is not None:
            matrix = _gltf_multiply(compose(parent), matrix)

        visiting.remove(bone)
        world[bone] = matrix
        return matrix

    return {
        uid: replace(binding, joint_node_matrices=tuple(
            _gltf_multiply(align, compose(bone)) for bone in binding.bone_ids
        ))
        for uid, binding in bindings.items()
    }

def _gadget_root_alignment(bindings, root, source_root, pose: _GadgetPose):
    root_matrices = [
        matrix
        for binding in bindings.values()
        for bone, matrix in zip(binding.bone_ids, _default_joint_node_matrices(binding))
        if bone == root
    ]

    if not root_matrices and pose.allow_source_root:
        root_matrices.append(source_root)
    if not root_matrices:
        raise ValueError("Missing or conflicting gadget root bind pose")

    bind_root = root_matrices[0]
    for matrix in root_matrices[1:]:
        if any(abs(a - b) > 0.0001 for a, b in zip(bind_root, matrix)):
            raise ValueError("Missing or conflicting gadget root bind pose")

    alignment = _gltf_multiply(bind_root, invert_gltf_matrix(source_root))
    if not pose.display_upright:
        return alignment

    # doorway panels are displayed upright in place of runtime placement
    upright = (
        1.0, 0.0, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0,
        0.0, -1.0, 0.0, 0.0,
        0.0, 0.0, 0.0, 1.0,
    )
    return _gltf_multiply(upright, alignment)

def resolve_gadget_state_bindings(model_uid, payload, bindings):
    """Apply the selected animation endpoint to the gadget's mesh bindings"""
    pose = _GADGET_POSES.get(model_uid)
    if pose is None:
        return bindings

    if set(bindings) != set(pose.geometry_uids):
        raise ValueError("Gadget state geometry changed")
    channels = read_gadget_animation_endpoint(payload, pose.clip_uid, allow_event=pose.allow_event)

    from src.skeleton import read_skeleton_parents

    used = {bone for binding in bindings.values() for bone in binding.bone_ids}
    graphs = [
        graph for graph in read_skeleton_parents(payload)
        if used.issubset(graph)
    ]
    if len(graphs) != 1:
        raise ValueError("Missing or ambiguous gadget state skeleton")
    graph = graphs[0]
    roots = [bone for bone, parent in graph.items() if parent is None]
    if len(roots) != 1 or set(channels) - set(graph) - {0}:
        raise ValueError("Gadget animation skeleton changed")
    root = roots[0]

    source = {
        bone: _read_gadget_bone_matrix(payload, bone, is_root=(parent is None))
        for bone, parent in graph.items()
    }

    local = _gadget_local_pose(graph, source, channels)

    align = _gadget_root_alignment(bindings, root, source[root], pose)

    return _apply_gadget_world_pose(bindings, graph, local, align)

def resolve_gridlock_bindings(model_uid, payload, bindings):
    """Assemble Trax stack using its inspected global skeleton pose"""
    if model_uid != 0x27EFAE16B8:
        return bindings

    expected = {
        0x27403BEC74: (0xEC5BF5EC, 0x723F604F, 0x053850D9, 0x9C310163),
        0x27403BF336: (0x90FF584A,),
        0x27403BF33D: (0xE7F868DC,),
        0x27403BF344: (0x7EF13966,),
        0x27403BF34B: (0x09F609F0,),
        0x27403BF352: (0x97929C53,),
        0x27403BFACA: (0xE095ACC5,),
        0x27403BFAD1: (0x799CFD7F,),
        0x28C3960081: (0xDA215DB7, 0x4445C814, 0x3342F882, 0xAA4BA938),
        0x28C396008C: (0x3B96A7C4,),
    }
    if set(bindings) != set(expected) or any(bindings[geometry].bone_ids != bones for geometry, bones in expected.items()):
        raise ValueError("Gridlock source mesh bindings changed")

    from src.skeleton import read_skeleton_parents

    graphs = read_skeleton_parents(payload)
    if len(graphs) != 1:
        raise ValueError("Gridlock source skeleton is missing or ambiguous")
    graph = graphs[0]
    if graph.get(0xB6C65665, -1) is not None or graph.get(0x22E53C03) != 0xB6C65665 or graph.get(0xE26227A3) != 0x22E53C03:
        raise ValueError("Gridlock source skeleton ancestry changed")

    resolved = dict(bindings)
    for geometry, bones in expected.items():
        parent = 0xE26227A3 if geometry == 0x27403BEC74 else 0x22E53C03
        matrices = []

        for bone in bones:
            if graph.get(bone) != parent:
                raise ValueError("Gridlock source bone ancestry changed")

            signature = struct.pack("<II", 0x7435F76B, bone)
            offset = payload.find(signature)
            if offset < 0 or payload.find(signature, offset + 1) >= 0:
                raise ValueError("Missing or ambiguous Gridlock global pose")
            if offset + 94 > len(payload):
                raise ValueError("Truncated Gridlock global pose")
            if payload[offset + 8] != 2 or payload[offset + 17] != 0:
                raise ValueError("Unsupported Gridlock pose parent record")

            marker, zero, kind = struct.unpack_from("<III", payload, offset + 18)
            if (marker & 0xFFFF0000) != 0xFBF80000 or zero or kind != 0x49BD46F3:
                raise ValueError("Unsupported Gridlock global pose layout")

            values = struct.unpack_from("<16f", payload, offset + 30)
            if not all(math.isfinite(value) for value in values) or values[3] != 0.0 or values[11] != 0.0 or abs(sum(value * value for value in values[4:8]) - 1.0) > 0.001:
                raise ValueError("Invalid Gridlock global pose")

            matrices.append(_pose_to_gltf_matrix(BoneTransform(bone, values[:3], values[4:8])))

        binding = bindings[geometry]
        if geometry == 0x28C3960081 and any(abs(actual - original) > 0.0001 for matrix, original_matrix in zip(matrices, _default_joint_node_matrices(binding)) for actual, original in zip(matrix, original_matrix)):
            raise ValueError("Gridlock base pose no longer matches its bind frame")

        resolved[geometry] = replace(binding, joint_node_matrices=tuple(matrices))
    return resolved

def resolve_retracted_montagne_parts(model_uid, parts):
    if model_uid != 0x2E78D1D7D0:
        return parts

    expected = {
        0x53984ECCB: (8196, 753, 76, 108, 94, 84, 72, 2010, 88),
        0x7FE537C85: (2416, 416, 136, 62),
    }
    if {part.uid for part in parts} != set(expected):
        raise ValueError("Retracted Montagne geometry changed")

    resolved = []
    for part in parts:
        if tuple(island.material_id for island in part.islands) != tuple(range(len(expected[part.uid]))) or tuple(len(island.faces) for island in part.islands) != expected[part.uid]:
            raise ValueError("Retracted Montagne material islands changed")
        if part.binding is None or not part.joints or not part.weights:
            raise ValueError("Retracted Montagne glass bindings are missing")

        islands = []
        for island in part.islands:
            faces = island.faces

            if part.uid == 0x53984ECCB and island.material_id in {2, 3, 4, 5, 6}:
                # Hide overlapping damage states on the intact window
                faces = ()
            elif island.material_id != 0:
                if part.uid == 0x7FE537C85:
                    faces = ()
                else:
                    # Keep glass belonging to the fixed viewing window
                    faces = tuple(
                        face for face in faces
                        if all(part.binding.bone_ids[joint] == 0xB6C65665 for vertex in face for joint, weight in zip(part.joints[vertex], part.weights[vertex]) if weight > 0.000001)
                    )
            # Preserve empty slots so material assignments do not shift
            islands.append(replace(island, faces=faces))
        expected_kept = (
            (8196, 58, 0, 0, 0, 0, 0, 456, 12)
            if part.uid == 0x53984ECCB else (2416, 0, 0, 0)
        )
        if tuple(len(island.faces) for island in islands) != expected_kept:
            raise ValueError("Retracted Montagne glass ownership changed")

        resolved.append(replace(part, islands=tuple(islands)))

    return tuple(resolved)

def _select_export_geometry(model_uid: int, geometry_records: tuple[AssetRecord, ...], *, source_uid: int | None) -> tuple[tuple[AssetRecord, ...], set[int] | None]:
    """Select physical meshes and return any explicit UID filter used by later stages"""
    selected_gadget_parts = {
        0x23D027E29C: {0x21A362D419}, # Nomad's deployed Airjab
        0x650A6148DE: {0x652C34E0BA}, # Solid Snake's intact OSP pickup
        0xAF48BFE3D: {0x127FB53F50}, # Lion's flying EE-ONE-D
        0x3B6B1B84DD: {0x3D9BF49AF8}, # Ace folded charge. Exclude debris
        0x2E78D1D7D0: {0x53984ECCB, 0x7FE537C85}, # Montagne retracted shield
        0x27EFAE1DD9: {0x23AEC3C7AD}, # Gridlock opened unit. Exclude alternate plates/hull
        0x40705E87F8: {0x3D9BF75BAC}, # Zero intact camera. Exclude split debris/effects
        0x6175F5EF50: {0x6146089EDC}, # Rauora intact single-door panel
        0x6175F5EF52: {0x6146089EDC}, # Rauora intact double-door panel

        0x106FD4831: {0x53984EC3C}, # Ash breaching round
        0x233A0B4871: {0x8ABBDCFAB}, # Capitao asphyxiating bolt
        0x2FF67F4533: {0x8ABBDCFB5}, # Capitao smoke bolt
        0x38F88B7544: {0x3DF910FBA5}, # Tachanka Shumikha round
        0xDEAEB76B3: {0xEF86253C8}, # Zofia impact round
        0x8433CF697: {0xEF86253BC}, # Zofia concussion round
        0x69837CC04E: {0x690524BB81}, # Noor projectile

        0x573DBEB520: {0x54B739A877, 0x5747C1552C}, # Thorn body and safety pin

        # Frost intact open trap, exclude overlapping damaged version and debris
        0x3C8F4197B2: {0x5C22D58AE},

        0xADC64DD6D: {0xBE89714C4, 0xBE89714DC}, # Ying closed Candela
        0x96ED81F00: {0x919A892A3, 0x8E67F74C2},
        0x96ED81E97: {0x959B5CD79}, # Hibana deployed X-KAIROS pellet

        # Physical assemblies omit alternate states, debris and runtime effects
        0x30F8369D2C: {0x2F353E1144}, # Amaru
        0x2FF67F5827: {0x840698B59}, # Capitao
        0x62BFAA96B1: {0x629C1EA985}, # Denari
        0x13D0BCD6A8: {0x12FF7CAA4B}, # Dokkaebi
        0x59A6BD7EA9: {0x5909BEFB88}, # Grim
        0x30E706D5DD: {0x109D47E5E}, # Glaz
        0x1F7D4C7B04: {0x1F9E6BA562}, # Maverick
        0x24F948E73E: {0x2428EF0A21}, # Mozzie Pest
        0x2E78D2C22E: {0x21A362D171, 0x21A362D180}, # Nomad
        0x55DC2F2157: {0x5514C1781B}, # Osa
        0x547BC75B93: {0x53984ECB0, 0x53984ECAF}, # Pulse
        0x6047CFE767: {0x60E0180978}, # Rauora
        0x64D62E744E: {0x652C34E0A6}, # Solid Snake
        0x5A363A3B24: {0x5A458A033E}, # Solis
        0x38A4AB07DC: {0x3B877D0A80}, # Tachanka
        0x532A0CC9AF: {0x533BA798CC, 0x54D9F7AA17}, # Thunderbird
        0x548AE6FACB: {0x6655068E0A}, # Vigil
        0x40705E87F6: {0x3F6D411222, 0x4164448959}, # Zero
        0xE7E584CB5: {0xE6DD56BED, 0x53984EC3C}, # Zofia
        0x67B7BE27EC: {
            0x6885BA73FA,
            0x6885BA7403,
            0x690524BB81,
            0x690524BB88,
        },
    }.get(model_uid)

    if source_uid is not None:
        from src.environment import ENVIRONMENT_ASSETS

        asset = ENVIRONMENT_ASSETS.get(model_uid)
        selected_gadget_parts = set(asset.mesh_uids) if asset is not None else {model_uid}

    if selected_gadget_parts is not None:
        geometry_records = tuple(
            record for record in geometry_records
            if record.uid in selected_gadget_parts
        )
        if {record.uid for record in geometry_records} != selected_gadget_parts:
            raise ValueError(f"Gadget geometry changed for {model_uid:016X}")

    if model_uid == 0x0000000106FC47E2:
        # package also contains debris and duplicate split geometry
        geometry_records = tuple(
            record for record in geometry_records
            if record.uid == 0x00000005545C2035
        )
        if len(geometry_records) != 1:
            raise ValueError("Castle intact barricade geometry changed")

    if model_uid == 0x00000064935FA57D:
        # Runtime scan planes, pulse domes and beam, not physical gadget parts
        effect_geometry = {
            0x0000004B096F9DBE,
            0x0000004CDFA0642A,
            0x0000006529005221,
            0x00000065290070B0,
            0x0000006643FA9D68,
        }
        geometry_records = tuple(
            record for record in geometry_records
            if record.uid not in effect_geometry
        )

    return geometry_records, selected_gadget_parts

def _align_tachanka_head(bindings: dict[int, MeshBinding], index: AssetIndex) -> dict[int, MeshBinding]:
    body_record = index.primary(0x156B73543D)
    if body_record is None:
        raise ValueError("Tachanka head alignment requires body model 156B73543D")

    body_bindings = read_mesh_bindings(load_asset_payload(body_record))
    body = body_bindings.get(0x9D00E0074)
    helmet = bindings.get(0x9D00E00BB)
    if body is None or helmet is None:
        raise ValueError("Tachanka attachment bindings have changed")

    body_frames = dict(zip(body.bone_ids, _default_joint_node_matrices(body)))
    helmet_frames = dict(zip(helmet.bone_ids, _default_joint_node_matrices(helmet)))
    shared_bones = body_frames.keys() & helmet_frames.keys()
    if HOST_HEAD_ROOT not in shared_bones or len(shared_bones) < 3:
        raise ValueError("Insufficient shared bones for Tachanka head alignment")

    correction = _gltf_multiply(body_frames[HOST_HEAD_ROOT], invert_gltf_matrix(helmet_frames[HOST_HEAD_ROOT]))
    for bone_id in shared_bones:
        bone_correction = _gltf_multiply(body_frames[bone_id], invert_gltf_matrix(helmet_frames[bone_id]))
        if max(abs(a - b) for a, b in zip(correction, bone_correction)) > 1e-4:
            raise ValueError("Tachanka body and helmet attachment frames disagree")

    # Apply same correction to the helmet, face and eyes
    return {
        uid: replace(
            binding,
            joint_node_matrices=tuple(
                _gltf_multiply(correction, frame)
                for frame in _default_joint_node_matrices(binding)
            ),
        )
        for uid, binding in bindings.items()
    }

def _restore_left_forearm(part, payload, skeletons):
    """Restore the unweighted elbow joint omitted from 2 body skin tables"""

    if part.uid not in (0x33B80B99F5, 0x29E1B733CA): # Thunderbird, Warden
        return part

    upper, forearm, hand = 0xEB830ADA, 0x89B93A80, 0xB675F36C
    binding = part.binding

    if binding is None or forearm in binding.bone_ids:
        return part

    graphs = skeletons.get(part.uid, ())

    if len(graphs) != 1 or graphs[0].get(hand) != forearm or graphs[0].get(forearm) != upper:
        raise ValueError(f"Unexpected left arm hierarchy for {part.uid:016X}")

    frames = _default_joint_node_matrices(binding)

    for uid in (upper, hand):
        if binding.bone_ids.count(uid) != 1:
            raise ValueError(f"Missing or ambiguous arm joint {uid:08X}")

        expected = frames[binding.bone_ids.index(uid)]
        actual = _pose_to_gltf_matrix(_read_skeleton_pose(payload, uid, is_root=False))

        if max(abs(a - b) for a, b in zip(actual, expected)) > 0.0001:
            raise ValueError(f"Left arm bind pose mismatch for {uid:08X}")

    pose = _read_skeleton_pose(payload, forearm, is_root=False)
    inverse = invert_matrix(_pose_to_siege_matrix(pose))

    # Append after palette resolution so every existing vertex keeps its joint indices
    restored = replace(
        binding,
        bone_ids=binding.bone_ids + (forearm,),
        inverse_bind_matrices=binding.inverse_bind_matrices + (inverse,),
        joint_node_matrices=frames + (_pose_to_gltf_matrix(pose),),
    )

    return replace(part, binding=restored)

def _restore_iana_feet(part, payload, skeletons):
    """Restore Unit Designation's ankle joints above the weighted boot chains"""

    if part.uid != 0x59FF6F26AD:
        return part

    binding = part.binding

    # Leg, foot, boot, toe
    chains = (
        (0x060DF401, 0x58988870, 0x2C00D389, 0x97E7EB65), # Left
        (0x863D09FC, 0x9B14362C, 0x3EAE2763, 0x722C1457), # Right
    )

    if binding is None or all(foot in binding.bone_ids for _, foot, _, _ in chains):
        return part

    graphs = skeletons.get(part.uid, ())

    if len(graphs) != 1 or binding.joint_node_matrices:
        raise ValueError("Unexpected Iana Elite skeleton or bind space")

    graph = graphs[0]

    def source(uid):
        return _pose_to_siege_matrix(_read_skeleton_pose(payload, uid, is_root=False))

    def bind_to_source(uid):
        matrix = binding.inverse_bind_matrices[binding.bone_ids.index(uid)]
        return multiply_matrices(matrix, source(uid))

    ids = []
    inverses = []

    for leg, foot, boot, toe in chains:
        if foot in binding.bone_ids:
            continue

        if any(binding.bone_ids.count(uid) != 1 for uid in (leg, boot, toe)):
            raise ValueError(f"Missing or ambiguous boot chain for {foot:08X}")

        if graph.get(foot) != leg or graph.get(boot) != foot or graph.get(toe) != boot:
            raise ValueError(f"Unexpected boot hierarchy for {foot:08X}")

        # The boot and toe must agree on the offset from mesh to skeleton space
        offset = bind_to_source(boot)
        check = bind_to_source(toe)

        if max(abs(a - b) for a, b in zip(offset, check)) > 0.0001:
            raise ValueError(f"Inconsistent boot bind pose for {foot:08X}")

        ids.append(foot)
        inverses.append(multiply_matrices(offset, invert_matrix(source(foot))))

    restored = replace(
        binding,
        bone_ids=binding.bone_ids + tuple(ids),
        inverse_bind_matrices=binding.inverse_bind_matrices + tuple(inverses),
    )

    return replace(part, binding=restored)

def _align_elite_body(model_uid, payload, bindings):
    """Align the body skin to the source skeleton without moving the holster"""
    geometry = {
        0x1FE7E5B140: 0x1FE7E5CF62, # Blitz - Panzerstärke
        0x5B18A6E54E: 0x5B18A6E586, # Finka - QCR Exo Prototype NH02
    }.get(model_uid)

    if geometry is None:
        return bindings

    body = bindings.get(geometry)
    if body is None or body.joint_node_matrices:
        raise ValueError(f"Unexpected Elite body binding for {model_uid:016X}")

    def shifted(frame, offset):
        position = tuple(a + b for a, b in zip(frame[12:15], offset))
        return frame[:12] + position + frame[15:]

    frames = _default_joint_node_matrices(body)

    # Both upper arms and the left foot must agree on 1 translation
    offset = None

    for uid in (0xEB830ADA, 0x6BB3F727, 0x58988870):
        if body.bone_ids.count(uid) != 1:
            raise ValueError(f"Missing or ambiguous Elite body joint {uid:08X}")

        frame = frames[body.bone_ids.index(uid)]
        source = _pose_to_gltf_matrix(_read_skeleton_pose(payload, uid, is_root=False))

        if offset is None:
            offset = tuple(source[i] - frame[i] for i in range(12, 15))

        if not all(abs(a - b) <= 0.0001 for a, b in zip(source, shifted(frame, offset))):
            raise ValueError(f"Elite body alignment mismatched at {uid:08X}")

    aligned = tuple(shifted(frame, offset) for frame in frames)

    return {
        **bindings,
        geometry: replace(body, joint_node_matrices=aligned)
    }

def _prepare_mesh_bindings(model_uid: int, model_payload: bytes | None, index: AssetIndex, selected_mesh_uids: set[int] | None) -> dict[int, MeshBinding]:
    bindings = {}
    if model_payload is not None:
        bindings = read_mesh_bindings(model_payload)
        if selected_mesh_uids is not None:
            bindings = {
                uid: binding for uid, binding in bindings.items()
                if uid in selected_mesh_uids
            }
        bindings = resolve_static_attachment_bindings(model_payload, bindings)
        bindings = resolve_attachment_frames(bindings)
        bindings = resolve_static_face_bindings(bindings, model_payload)
        bindings = _align_elite_body(model_uid, model_payload, bindings)

    if model_uid == 0x156B734234:
        bindings = _align_tachanka_head(bindings, index)

    bindings = resolve_gadget_state_bindings(model_uid, model_payload, bindings)
    return resolve_gridlock_bindings(model_uid, model_payload, bindings)

def _prepare_material_slots(model_uid: int, parts: tuple[MeshPart, ...], model_payload: bytes | None, texture_uids: tuple[int, ...], decoded_textures: list[tuple[int, int, str]]) -> tuple[tuple[MeshPart, ...], tuple[MaterialTextures, ...]]:
    """Map each part's local material slots into a single glTF material list"""
    if model_payload is None:
        return parts, ()

    part_texture_sets = resolve_material_texture_sets(model_payload, texture_uids, (part.uid for part in parts))
    if not any(part_texture_sets):
        return parts, ()

    export_parts = []
    all_slots = []
    for part, texture_sets in zip(parts, part_texture_sets):
        slot_ids = tuple(dict.fromkeys(island.material_id for island in part.islands))

        # Mozzie's launcher stores textures in numeric slot order
        if (model_uid, part.uid) == (0x24F948E738, 0x278FADDBCA):
            if slot_ids != (0, 1, 2, 4, 3) or len(texture_sets) != 5:
                raise ValueError(f"Gadget material slots changed for {model_uid:016X}/{part.uid:016X}")
            slot_ids = tuple(sorted(slot_ids))

        offset = len(all_slots)
        slot_count = max(slot_ids, default=-1) + 1
        local_slots = [MaterialTextureSet() for _ in range(slot_count)]
        for slot_id, texture_set in zip(slot_ids, texture_sets):
            local_slots[slot_id] = texture_set
        all_slots.extend(local_slots)

        islands = tuple(
            replace(island, material_id=offset + island.material_id)
            for island in part.islands
        )
        export_parts.append(replace(part, islands=islands))
    return tuple(export_parts), resolve_export_material_textures(all_slots, decoded_textures)

def _tint_nitro_phone(model_uid, payload, parts, slots):
    handheld = model_uid == 0x53984ED15
    instance_uid = 0x5604AA30E2 if handheld else 0x5604AA303B
    marker = struct.pack("<QIHI", instance_uid, 0x1C5EE5B7, 1, 4)
    if payload is None or payload.count(marker) != 1:
        raise ValueError("Nitro Phone instance color record changed")

    offset = payload.index(marker) + len(marker)
    if offset + 16 > len(payload):
        raise ValueError("Truncated Nitro Phone instance color")
    color = struct.unpack_from("<4f", payload, offset)
    if not all(0.0 <= value <= 1.0 for value in color):
        raise ValueError("Invalid Nitro Phone instance color")

    shell_ids = [
        i for i, slot in enumerate(slots)
        if (slot.material_uid, slot.shader_uid) == (0x5604AA55D0, 0x4787DF5D80)
    ]
    if len(shell_ids) != 1:
        raise ValueError("Nitro phone casing material changed")
    shell_id = shell_ids[0]
    blue = replace(slots[shell_id], solid_color=color)
    if not handheld:
        return parts, slots[:shell_id] + (blue,) + slots[shell_id + 1:]

    # The handset casing and controls share a material island
    part, = parts
    island, = [item for item in part.islands if item.material_id == shell_id]
    neighbors = {}
    for face in island.faces:
        points = [part.vertices[i] for i in face]
        for point in points:
            neighbors.setdefault(point, set()).update(points)

    # Start at the antenna tip, the casing vertex with the highest local Y
    pending = {max(neighbors, key=lambda point: point[1])}
    casing = set()

    while pending:
        point = pending.pop()
        casing.add(point)
        pending.update(neighbors[point] - casing)

    shell_faces, controls = [], []
    for face in island.faces:
        target = shell_faces if part.vertices[face[0]] in casing else controls
        target.append(face)
    if (len(shell_faces), len(controls)) != (2015, 776):
        raise ValueError("Nitro handset casing geometry changed")

    islands = tuple(
        replace(item, faces=tuple(controls)) if item is island else item
        for item in part.islands
    )
    islands += (replace(island, material_id=len(slots), faces=tuple(shell_faces)),)
    return (replace(part, islands=islands),), slots + (blue,)

SHARED_WEAPON_PARTS = {
    # Each pair holds a registry record UID and a mesh UID. Skeletons use None
    0x9B2CAF2E: (
        (0xA2F22E57, 0x53984ECF8),
        (0xA2F23073, 0x53984EC3C),
        (0xA2F22E68, None),
    ),
    0x106FD4831: ((0xA2F23073, 0x53984EC3C),),
    0xE7E584CB5: ((0xA2F23073, 0x53984EC3C),),
}

def include_shared_weapon_parts(model_uid, payload, children, index):
    from src import operator_registry as registry
    from src.metadata import parse_file_metadata

    owner = index.primary(registry.REGISTRY_UID)
    if owner is None or payload is None:
        raise ValueError("Shared weapon source is missing from the asset index")

    skeleton_type = 0x74EC82B7
    records = registry._read_records(owner.archive, extra_types=(CURRENT_MESH, skeleton_type))
    raw = load_asset_payload(owner)
    fragments = []
    geometry = list(children.get(model_uid, ()))

    for uid, mesh_uid in SHARED_WEAPON_PARTS[model_uid]:
        kind = skeleton_type if mesh_uid is None else CURRENT_MESH
        entry = registry._record(records, uid, kind)
        if entry.container_offset != owner.container_offset or struct.pack("<Q", uid) not in payload:
            raise ValueError(f"Unverified shared weapon reference {uid:016X}")

        start = entry.payload_offset
        header = parse_file_metadata(raw[start:start + 4116])
        if (header.uid, header.file_type) != (uid, kind):
            raise ValueError(f"Shared weapon header changed for {uid:016X}")
        fragment = raw[start:start + header.data_offset + len(entry.data)]

        if mesh_uid is not None:
            if set(read_mesh_bindings(fragment)) != {mesh_uid}:
                raise ValueError(f"Shared mesh binding changed for {uid:016X}")
            geometry.append(mesh_uid)
        fragments.append(fragment)

    return payload + b"".join(fragments), {**children, model_uid: geometry}

def export_model(model_uid: int, children: Mapping[int, Iterable[int]], index: AssetIndex, output_directory: str | Path, *, source_uid: int | None = None) -> ModelExportResult:
    """Resolve the selected meshes, materials and skeletons then write glTF"""
    output_directory = Path(output_directory).resolve()
    output_directory.mkdir(parents=True, exist_ok=True)

    owner_uid = model_uid if source_uid is None else source_uid
    model_record = index.primary(owner_uid)
    model_payload = load_asset_payload(model_record) if model_record is not None else None

    if model_uid in SHARED_WEAPON_PARTS:
        model_payload, children = include_shared_weapon_parts(model_uid, model_payload, children, index)

    geometry_records = resolve_geometry_records(owner_uid, children, index)
    geometry_records, selected_gadget_parts = _select_export_geometry(model_uid, geometry_records, source_uid=source_uid)
    mesh_bindings = _prepare_mesh_bindings(model_uid, model_payload, index, selected_gadget_parts)

    parts = decode_mesh_parts(geometry_records, mesh_bindings)
    parts = resolve_retracted_montagne_parts(model_uid, parts)

    if model_uid in {0x233A0B4871, 0x2FF67F4533}:
        # Approximate the bolt atlas orientation by flipping V and tangent handedness
        parts = tuple(
            replace(
                part,
                uvs=[(u, 1.0 - v) for u, v in part.uvs],
                tangents=[
                    (x, y, z, -w) for x, y, z, w in part.tangents
                ],
            )
            for part in parts
        )

    texture_uids = resolve_texture_uids(owner_uid, children, index)

    if selected_gadget_parts is not None or model_uid in (
        0x0000000106FC47E2,
        0x0000000ADC64DD6D,
        0x000000096ED81F00,
    ):
        # decode only textures used by selected intact mesh
        selected_materials = resolve_material_texture_sets(model_payload, texture_uids, (record.uid for record in geometry_records),)
        texture_uids = tuple(sorted({
            texture_uid
            for slots in selected_materials
            for slot in slots
            for selector in slot.selectors
            for texture_uid in selector.texture_uids
        }))
        if not texture_uids:
            raise ValueError("Selected gadget textures are missing")

    (
        decoded_textures,
        diffuse,
        normal,
        specular
    ) = decode_model_textures(texture_uids, index, output_directory)

    export_parts, material_textures = _prepare_material_slots(model_uid, parts, model_payload, texture_uids, decoded_textures)
    export_parts, material_textures = prepare_intact_glass(model_uid, export_parts, material_textures)

    if model_uid in (0x119CF4D22, 0x53984ED15):
        export_parts, material_textures = _tint_nitro_phone(model_uid, model_payload, export_parts, material_textures)

    if model_uid in (0x5F4C5238DE, 0x6075D21103):
        # These paint values come from the tutorial and Oregon map instances
        prop_colors = {
            0x6240E0F31D: (0.5, 0.0, 0.0, 1.0),
            0x6240E0F55F: (0.0, 0.0, 0.0, 1.0),
            0x5F719EB2DB: (0.0, 0.0, 0.0, 1.0),
        }
        material_textures = tuple(
            replace(slot, solid_color=prop_colors[slot.material_uid])
            if slot.material_uid in prop_colors else slot
            for slot in material_textures
        )

    material_textures = tuple(
        bake_tinted_material(slot, output_directory)
        for slot in material_textures
    )

    part_count = len(parts)
    vertex_count = sum(len(part.vertices) for part in parts)
    triangle_count = sum(len(island.faces) for part in export_parts for island in part.islands)
    skeletons = resolve_model_skeletons(model_payload, index) if model_payload is not None else {}

    export_parts = tuple(_restore_left_forearm(part, model_payload, skeletons) for part in export_parts)
    export_parts = tuple(_restore_iana_feet(part, model_payload, skeletons) for part in export_parts)

    gltf_path = write_gltf(
        model_uid,
        export_parts,
        output_directory,
        diffuse=diffuse,
        normal=normal,
        specular=specular,
        material_textures=material_textures or None,
        skeletons=skeletons,
        head_bone_ids=source_head_bone_ids(model_payload) if model_payload is not None else ()
    )

    return ModelExportResult(
        model_uid=model_uid,
        part_count=part_count,
        vertex_count=vertex_count,
        triangle_count=triangle_count,
        texture_count=len(decoded_textures),
        diffuse=diffuse,
        normal=normal,
        specular=specular,
        gltf_path=gltf_path
    )