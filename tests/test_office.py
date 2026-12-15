"""Small Open Packaging Convention fixtures with no Office installation or data."""

import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from xml.sax.saxutils import quoteattr

from packready import office
from packready.scanner import scan


def relationships(*items):
    result = ['<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
    for index, (kind, target, external) in enumerate(items):
        mode = ' TargetMode="External"' if external else ""
        result.append(
            f'<Relationship Id="rId{index}" Type="https://example.org/{kind}" Target={quoteattr(target)}{mode}/>'
        )
    return "\n".join([*result, "</Relationships>"])


class OfficeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def package(self, name, part, xml, members=()):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("_rels/.rels", relationships())
            archive.writestr(part, xml)
            for member in members:
                archive.writestr(member, b"synthetic media")
        return path

    def test_presentation_external_assets_resolve_from_deck_and_keep_slide_context(self):
        self.package(
            "decks/trip.pptx",
            "ppt/slides/_rels/slide3.xml.rels",
            relationships(
                ("image", "../art/Lake%20view.png", True),
                ("video", "clips/intro.mp4", True),
                ("hyperlink", "https://example.org/visit", True),
                ("image", "../media/image1.png", False),
            ),
            ["ppt/media/image1.png"],
        )
        (self.root / "art").mkdir()
        (self.root / "art/Lake view.png").write_bytes(b"image")
        report = scan(self.root)
        self.assertEqual(report["coverage"]["formats"], {"PowerPoint": 1})
        self.assertEqual(report["summary"]["references"], 2)
        self.assertEqual(report["summary"]["resolved"], 1)
        self.assertEqual(report["summary"]["web_links_skipped"], 1)
        self.assertEqual(len(report["findings"]), 1)
        missing = report["findings"][0]
        self.assertEqual(missing["target"], "decks/clips/intro.mp4")
        self.assertEqual(missing["sources"][0]["part"], "ppt/slides/slide3.xml")
        (self.root / "decks/clips").mkdir()
        (self.root / "decks/clips/intro.mp4").write_bytes(b"video")
        self.assertEqual(scan(self.root)["status"], "clear")

    def test_external_spreadsheet_and_remote_word_picture_are_masked(self):
        self.package(
            "Sales.xlsm",
            "xl/externalLinks/_rels/externalLink1.xml.rels",
            relationships(("externalLinkPath", "file:///D:/Personal/Raw.xlsx", True)),
        )
        self.package(
            "Summary.docx",
            "word/_rels/document.xml.rels",
            relationships(("image", "https://example.org/Personal/img.jpg?signature=hidden", True)),
        )
        report = scan(self.root)
        self.assertEqual(report["coverage"]["formats"], {"Excel": 1, "Word": 1})
        self.assertEqual({item["kind"] for item in report["findings"]}, {"external", "remote"})
        for private in ("Personal", "signature", "hidden"):
            self.assertNotIn(private, json.dumps(report))

    def test_missing_embedded_media_is_distinct_from_a_loose_file(self):
        self.package(
            "notes.docm",
            "word/_rels/document.xml.rels",
            relationships(("image", "media/image1.png", False)),
        )
        (self.root / "image1.png").write_bytes(b"unrelated")
        report = scan(self.root)
        self.assertEqual(report["findings"][0]["kind"], "media")
        self.assertEqual(report["summary"]["blockers"], 1)
        self.assertIn("notes.docm", report["findings"][0]["target"])

    def test_malformed_or_encrypted_package_is_a_review_and_still_hashable(self):
        path = self.root / "presentation.pptx"
        path.write_bytes(b"not a ZIP")
        report = scan(self.root, hashes=True)
        self.assertEqual(report["status"], "review")
        self.assertEqual(report["findings"][0]["kind"], "office")
        self.assertEqual(report["files"][0]["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_embedded_media_is_never_decompressed(self):
        path = self.package(
            "notes.docx",
            "word/_rels/document.xml.rels",
            relationships(("image", "media/img.png", False)),
            ["word/media/img.png"],
        )
        accessed = []
        real_open = zipfile.ZipFile.open

        def track(archive, member, *args, **kwargs):
            accessed.append(member.filename)
            return real_open(archive, member, *args, **kwargs)

        with patch.object(zipfile.ZipFile, "open", track):
            report = scan(self.root, hashes=True)
        self.assertEqual(report["status"], "clear")
        self.assertEqual(accessed, ["_rels/.rels", "word/_rels/document.xml.rels"])
        self.assertEqual(report["files"][0]["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_invalid_xml_missing_metadata_and_package_limits_are_never_clear(self):
        for xml in (
            "<Relationships>",
            "<!DOCTYPE x><Relationships/>",
            "<x/>",
            '<Relationships><Relationship Type="image"/></Relationships>',
        ):
            with self.subTest(xml=xml):
                self.package("book.xlsx", "xl/_rels/workbook.xml.rels", xml)
                self.assertEqual(scan(self.root)["findings"][0]["kind"], "office")
        with zipfile.ZipFile(self.root / "book.xlsx", "w") as archive:
            archive.writestr("doc.xml", b"invalid")
        self.assertEqual(scan(self.root)["status"], "review")
        self.package("book.xlsx", "xl/_rels/workbook.xml.rels", relationships())
        for limit in ("MAX_PART", "MAX_TOTAL", "MAX_MEMBERS", "MAX_RELS"):
            with self.subTest(limit=limit), patch.object(office, limit, 1):
                self.assertEqual(scan(self.root)["status"], "review")
        with patch("packready.scanner.MAX_PACKAGE", 10):
            self.assertEqual(scan(self.root)["status"], "review")
