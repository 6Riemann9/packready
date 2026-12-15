"""Inspect Office Open XML relationships in place, without extracting document content."""

from __future__ import annotations

import posixpath
import zipfile
import zlib
from collections.abc import Callable
from typing import BinaryIO
from urllib.parse import unquote
from xml.parsers import expat

from .readers import Reference

OFFICE_FORMATS = {
    ".docx": "Word",
    ".docm": "Word",
    ".xlsx": "Excel",
    ".xlsm": "Excel",
    ".pptx": "PowerPoint",
    ".pptm": "PowerPoint",
    ".ppsx": "PowerPoint",
    ".ppsm": "PowerPoint",
}
MAX_PACKAGE = 512 * 1024 * 1024
MAX_PART = 2 * 1024 * 1024
MAX_TOTAL = 12 * 1024 * 1024
MAX_RELS = 4096
MAX_MEMBERS = 30_000
MEDIA = {"video", "audio", "image", "media", "oleobject", "package"}


class OfficeError(ValueError):
    """The relationship metadata could not be inspected completely."""


def _source_part(name: str) -> str:
    if name == "_rels/.rels":
        return ""
    folder, filename = posixpath.split(name)
    return posixpath.join(posixpath.dirname(folder), filename.removesuffix(".rels"))


def _parse(xml: bytes, part: str, members: set[str], refs: list[Reference]):
    parser = expat.ParserCreate(namespace_separator="}")
    depth = 0

    def start(name, attributes):
        nonlocal depth
        depth += 1
        tag = name.rsplit("}", 1)[-1]
        if depth == 1 and tag != "Relationships":
            raise OfficeError("Missing relationships root.")
        if depth != 2 or tag != "Relationship":
            return
        target = attributes.get("Target", "").strip()
        kind = attributes.get("Type", "").rsplit("/", 1)[-1].casefold()
        mode = attributes.get("TargetMode", "Internal").casefold()
        if not target or not kind or mode not in {"internal", "external"}:
            raise OfficeError("Invalid relationship.")
        if mode == "external":
            # OPC external paths are relative to the document, not the XML part.
            refs.append(Reference(target, kind="link" if kind == "hyperlink" else "asset", part=part))
        elif kind in MEDIA:
            path = target.split("#", 1)[0].split("?", 1)[0].replace("\\", "/")
            member = posixpath.normpath(posixpath.join("/", posixpath.dirname(part), path)).lstrip("/")
            if member not in members and unquote(member) not in members:
                refs.append(Reference(member, kind="missing_media", part=part))

    def end(_):
        nonlocal depth
        depth -= 1

    def reject(*_):
        raise OfficeError("Unsupported XML declaration.")

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.StartDoctypeDeclHandler = reject
    parser.Parse(xml, True)


def read_office(stream: BinaryIO, tick: Callable[[], None]) -> list[Reference]:
    """Only relationship XML is decompressed. Embedded media stays inside the package."""
    found: list[Reference] = []
    try:
        with zipfile.ZipFile(stream) as archive:
            names = archive.namelist()
            members = set(names)
            if len(names) > MAX_MEMBERS or len(members) != len(names):
                raise OfficeError("Too many or duplicate document members.")
            if not {"[Content_Types].xml", "_rels/.rels"} <= members:
                raise OfficeError("The document is missing package metadata.")
            total = count = 0
            for item in archive.infolist():
                name = item.filename
                if not name.endswith(".rels") or posixpath.basename(posixpath.dirname(name)) != "_rels":
                    continue
                tick()
                count += 1
                total += item.file_size
                if count > MAX_RELS or item.file_size > MAX_PART or total > MAX_TOTAL:
                    raise OfficeError("Too much relationship metadata.")
                if (
                    item.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
                    or item.flag_bits & 1
                ):
                    raise OfficeError("Unsupported or encrypted metadata.")
                with archive.open(item) as metadata:
                    xml = metadata.read(MAX_PART + 1)
                if len(xml) != item.file_size:
                    raise OfficeError("Incomplete metadata.")
                _parse(xml, _source_part(name), members, found)
    except (
        expat.ExpatError,
        zipfile.BadZipFile,
        zlib.error,
        EOFError,
        NotImplementedError,
        UnicodeError,
        LookupError,
    ) as exc:
        raise OfficeError("Could not read Office relationships.") from exc
    return found
