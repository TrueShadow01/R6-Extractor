"""Regression tests for gadget and environment selection without game files."""

import struct
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from src.environment import (
    ENVIRONMENT_ASSETS,
    ENVIRONMENT_GROUPS,
    OPEN_DEFUSER,
    PLANTED_DEFUSER,
    EnvironmentAsset,
)
from src.gadgets import BREACH_ACTIVATOR, GADGETS, get_gadget
from src.model import _select_export_geometry, operator_model_jobs


def select_meshes(uid, meshes, *, source_uid=None):
    records = tuple(SimpleNamespace(uid=mesh) for mesh in meshes)
    selected, _ = _select_export_geometry(uid, records, source_uid=source_uid)
    return [record.uid for record in selected]


class GadgetEnvironmentTests(unittest.TestCase):
    def test_selection_uids_are_unique(self):
        grouped = [asset for group in ENVIRONMENT_GROUPS.values() for asset in group]
        uids = [asset.uid for asset in (*GADGETS, *grouped)]
        self.assertEqual(len(uids), len(set(uids)))

        for gadget in GADGETS:
            with self.subTest(gadget=gadget.name):
                self.assertEqual(get_gadget(gadget.uid), gadget)
                self.assertEqual(gadget.model_groups, ((gadget.uid,),))

        for asset in grouped:
            if isinstance(asset, EnvironmentAsset):
                with self.subTest(asset=asset.name):
                    self.assertEqual(ENVIRONMENT_ASSETS[asset.uid], asset)
                    self.assertEqual(operator_model_jobs(asset, None), [("environment", asset.uid)])

    def test_breach_activator_uses_gadget_route(self):
        uid = BREACH_ACTIVATOR.uid
        self.assertIn(BREACH_ACTIVATOR, ENVIRONMENT_GROUPS["Map props and equipment"])
        self.assertNotIn(uid, ENVIRONMENT_ASSETS)
        self.assertEqual(get_gadget(uid), BREACH_ACTIVATOR)

        payload = struct.pack("<HHIIQ", 0, 2, 0, 0x3A072DC1, uid)
        with patch("src.database.load_asset_index") as load_index, patch(
            "src.model.load_asset_payload", return_value=payload
        ):
            jobs = operator_model_jobs(BREACH_ACTIVATOR, "test.sqlite")
        load_index.assert_called_once_with("test.sqlite", {uid})
        self.assertEqual(jobs, [("gadget", uid)])

    def test_unknown_gadget_is_rejected(self):
        with self.assertRaises(ValueError):
            get_gadget(0)

    def test_defuser_variants_share_geometry_but_keep_distinct_jobs(self):
        self.assertNotEqual(OPEN_DEFUSER.uid, PLANTED_DEFUSER.uid)
        for asset in (OPEN_DEFUSER, PLANTED_DEFUSER):
            self.assertEqual(asset.mesh_uids, (0x51190D3C8,))
            meshes = select_meshes(asset.uid, [0x51190D3C8], source_uid=asset.owners[0][1])
            self.assertEqual(meshes, [0x51190D3C8])

    def test_camera_keeps_all_three_meshes(self):
        camera = ENVIRONMENT_ASSETS[0x10463D49ED]
        meshes = [0x10463D49CD, 0x10463D49ED, 0x10463F4192, 0x54D9F7CE5A]
        selected = select_meshes(camera.uid, meshes, source_uid=camera.owners[0][1])
        self.assertCountEqual(selected, [0x10463D49CD, 0x10463D49ED, 0x54D9F7CE5A])

    def test_camera_rejects_incomplete_geometry(self):
        camera = ENVIRONMENT_ASSETS[0x10463D49ED]
        with self.assertRaises(ValueError):
            select_meshes(camera.uid, [camera.uid], source_uid=camera.owners[0][1])

    def test_camera_owner_requires_marker_and_all_bindings(self):
        camera = ENVIRONMENT_ASSETS[0x10463D49ED]
        owner = camera.owners[0][1]
        header = struct.pack("<HHIIQ", 0, 2, 0, camera.owner_type, owner)
        payload = header + b"".join(camera.markers)
        with patch("src.model.read_mesh_bindings") as bindings:
            bindings.return_value = dict.fromkeys(camera.mesh_uids)
            self.assertTrue(camera._matches_owner_payload(payload, owner))
            self.assertFalse(camera._matches_owner_payload(header, owner))
            self.assertFalse(camera._matches_owner_payload(payload, owner + 1))
            bindings.return_value = {camera.uid: None}
            self.assertFalse(camera._matches_owner_payload(payload, owner))

    def test_gadget_variants_exclude_unwanted_meshes(self):
        cases = {
            # Selected model UID -> (required meshes, unwanted mesh)
            0x106FC47E2: ((0x5545C2035,), 0x539849000), # Castle
            0x96ED81F00: ((0x8E67F74C2, 0x919A892A3), 0x96ED893BA), # Hibana launcher
            0x96ED81E97: ((0x959B5CD79,), 0x96ED893BA),  # Deployed pellet
            0x573DBEB520: ((0x54B739A877, 0x5747C1552C), 0x54D9F43CF6), # Thorn
            0x67B7BE27EC: ( # Noor's loaded launcher
                (0x6885BA73FA, 0x6885BA7403, 0x690524BB81, 0x690524BB88),
                0x688A5ED3E8,
            ),
        }
        for uid, (required, unwanted) in cases.items():
            with self.subTest(uid=f"{uid:016X}"):
                self.assertEqual(get_gadget(uid).uid, uid)
                self.assertCountEqual(select_meshes(uid, (*required, unwanted)), required)
                with self.assertRaises(ValueError):
                    select_meshes(uid, required[1:])