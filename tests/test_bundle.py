"""Only fixture data is packed or extracted in these tests."""

import json
import os
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from packready import bundle
from packready.bundle import MANIFEST_NAME, create_bundle
from packready.manifest import read_report, verify
from packready.scanner import Cancelled, scan


class BundleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "original"
        self.zip = self.base / "trip.zip"
        (self.root / "art").mkdir(parents=True)
        (self.root / "route.md").write_text("![Map](art/地图.jpg)", encoding="utf-8")
        self.picture = self.root / "art" / "地图.jpg"
        self.picture.write_bytes(b"fixture\n" * 512)
        (self.root / ".git").mkdir()
        (self.root / ".git" / "info").write_text("omitted", encoding="utf-8")

    def test_zip_round_trip_against_embedded_manifest(self):
        result = create_bundle(self.root, self.zip)
        self.assertEqual(result["bundle"]["verified"], 2)
        self.assertEqual(result["bundle"]["size"], self.zip.stat().st_size)
        with zipfile.ZipFile(self.zip) as archive:
            self.assertEqual(set(archive.namelist()), {MANIFEST_NAME, "route.md", "art/地图.jpg"})
            manifest = json.loads(archive.read(MANIFEST_NAME))
            self.assertNotIn(str(self.root), json.dumps(manifest))
            self.assertTrue(manifest["coverage"]["hashed"])
            destination = self.base / "restored"
            archive.extractall(destination)
        comparison = verify(destination, read_report(destination / MANIFEST_NAME))
        self.assertTrue(comparison["match"])
        self.assertEqual(comparison["readiness"], "clear")

    def test_no_self_inclusion_or_overwrite(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            create_bundle(self.root, self.root / "archive.zip")
        with self.assertRaisesRegex(ValueError, ".zip"):
            create_bundle(self.root, self.base / "archive.txt")
        self.zip.write_text("keep", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "already exists"):
            create_bundle(self.root, self.zip)
        self.assertEqual(self.zip.read_bytes(), b"keep")

    def test_missing_assets_and_inventory_changes_do_not_publish(self):
        first = scan(self.root)
        self.picture.unlink()
        with self.assertRaisesRegex(ValueError, "blockers"):
            create_bundle(self.root, self.zip)
        with self.assertRaisesRegex(ValueError, "inventory changed"):
            create_bundle(self.root, self.zip, previous=first)
        self.assertFalse(self.zip.exists())

    def test_unportable_member_names(self):
        for first, second in [
            ("a", "A"),
            ("x", "NUL.txt"),
            ("x", "a\\b"),
            ("x", "a/../b"),
            ("x", "folder./f"),
            ("x", "C:drive"),
        ]:
            with self.subTest(second=second), self.assertRaises(ValueError):
                bundle._check_names([{"path": first}, {"path": second}])

    def test_change_after_hashing_fails_closed(self):
        def progress(phase, count, index):
            if phase == "Writing ZIP" and index == 0:
                self.picture.write_bytes(b"edited")

        with self.assertRaisesRegex(ValueError, "changed while packing"):
            create_bundle(self.root, self.zip, progress=progress)
        self.assertEqual(list(self.base.iterdir()), [self.root])

    def test_cancel_during_verification_removes_staging(self):
        cancel = threading.Event()

        def progress(phase, total, inspected):
            if phase == "Verifying ZIP":
                cancel.set()

        with self.assertRaises(Cancelled):
            create_bundle(self.root, self.zip, cancel=cancel, progress=progress)
        self.assertEqual(list(self.base.iterdir()), [self.root])

    def test_invalid_archive_never_published(self):
        def damaged(root, path, *args):
            path.write_bytes(b"not a complete archive")

        with (
            patch.object(bundle, "_write_archive", damaged),
            self.assertRaisesRegex(ValueError, "incomplete"),
        ):
            create_bundle(self.root, self.zip)
        self.assertEqual(list(self.base.iterdir()), [self.root])

    def test_concurrent_destination_creation_is_respected(self):
        def add_target(phase, total, index):
            if phase == "Verifying ZIP" and index == 1:
                self.zip.write_bytes(b"owned by someone else")

        with self.assertRaises(FileExistsError):
            create_bundle(self.root, self.zip, progress=add_target)
        self.assertEqual(self.zip.read_bytes(), b"owned by someone else")
        self.assertEqual(set(os.listdir(self.base)), {"original", "trip.zip"})
