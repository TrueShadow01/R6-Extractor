import struct
import unittest

from src.mesh import (
    read_bone_palettes,
    read_lod0_islands,
    read_skin_weights,
    read_tangent_frame
)

class SkinWeightTests(unittest.TestCase):
    def test_duplicate_joint_weights_are_combined(self):
        for stride, joints, raw in (
            (0x24, (23, 3, 6, 6), (177, 57, 14, 5)),
            (0x2C, (23, 3, 6, 0, 6, 0, 0, 0), (177, 57, 14, 0, 5, 0, 0, 0)),
        ):
            with self.subTest(stride=stride):
                payload = bytes(28) + bytes(joints) + bytes(raw)
                ids, weights = read_skin_weights(payload, 0, stride, 1, stride)

                self.assertEqual(ids[0], joints)
                self.assertEqual(weights[0][:3], (177 / 253, 57 / 253, 19 / 253))
                self.assertFalse(any(weights[0][3:]))

class MeshIslandTests(unittest.TestCase):
    def test_lod0_islands_preserve_face_ranges_and_material_ids(self):
        chunk_size = 64 * 6
        tris = 0
        tail = chunk_size * 2

        payload = bytearray(tail + 2 * 36)

        struct.pack_into("<HHH", payload, 0, 0, 1, 2)
        struct.pack_into("<HHH", payload, chunk_size, 0, 1, 2)
        struct.pack_into("<9I", payload, tail, 3, 0, 3, 0, 1, 4, 0, 0, 0)
        struct.pack_into("<9I", payload, tail + 36, 3, 3, 3, 1, 1, 7, 0, 0, 0)

        islands = read_lod0_islands(payload, tris, tail, 2)

        self.assertEqual([island.material_id for island in islands], [4, 7])
        self.assertEqual(islands[0].faces, ((0, 1, 2),))
        self.assertEqual(islands[1].faces, ((3, 4, 5),))

    def test_parallel_tangent_uses_perpendicular_fallback(self):
        payload = bytes(
            (
                255, 128, 128, 0,
                255, 128, 128, 0,
                128, 255, 128, 0
            )
        )

        normals, tangents = read_tangent_frame(payload, 0, 1)

        normal = normals[0]
        tangent = tangents[0][:3]

        dot = sum(
            normal_component * tangent_component
            for normal_component, tangent_component in zip(normal, tangent)
        )

        tangent_length = sum(
            component * component
            for component in tangent
        ) **  0.5

        self.assertAlmostEqual(dot, 0.0, places=6)
        self.assertAlmostEqual(tangent_length, 1.0, places=6)

    def test_bone_palette_accepts_known_states_and_preserves_bones(self):
        for state in (0, 1):
            with self.subTest(state=state):
                payload = bytearray(68 + 268)

                struct.pack_into("<HBBIB", payload, 68, state, 2, 0, 0, 2)

                payload[77:79] = bytes((3, 7))

                palettes = read_bone_palettes(payload, 0, 1, 1)

                self.assertEqual(
                    palettes,
                    (
                        (
                            3,
                            7
                        ),
                    )
                )

if __name__ == "__main__":
    unittest.main()
