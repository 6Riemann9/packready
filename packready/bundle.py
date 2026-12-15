"""Create a local travel ZIP, then verify each member before publishing it."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import unicodedata
import zipfile
from pathlib import Path

from . import storage
from .manifest import MAX_REPORT
from .scanner import Cancelled, scan

MANIFEST_NAME = ".packready/manifest.json"
_RESERVED = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.IGNORECASE)


def _check_names(files):
    """Reject names that would collide or change when extracted on another OS."""
    used = {}
    for file in files:
        path = file["path"]
        parts = path.split("/")
        if parts[0].casefold() == ".packready":
            raise ValueError("The .packready directory is reserved for the verification manifest.")
        prefix = []
        for part in parts:
            if (
                not part
                or part[-1] in ". "
                or _RESERVED.match(part)
                or any(ord(c) < 32 or c in '\\:*?"<>|' for c in part)
            ):
                raise ValueError(f"This filename is not portable across platforms: {path}")
            prefix.append(part)
            name = "/".join(prefix)
            key = unicodedata.normalize("NFC", name).casefold()
            if used.setdefault(key, name) != name:
                raise ValueError(f"These paths may collide on another computer: {name}, {used[key]}")


def _digest(stream, cancel, output=None):
    digest = hashlib.sha256()
    while chunk := stream.read(1024 * 1024):
        if cancel and cancel.is_set():
            raise Cancelled
        digest.update(chunk)
        if output is not None:
            output.write(chunk)
    return digest.hexdigest()


def _write_archive(root, temporary, report, manifest, progress, cancel):
    files = report["files"]
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
        for index, file in enumerate(files):
            if progress:
                progress("Writing ZIP", len(files), index)
            if cancel and cancel.is_set():
                raise Cancelled
            path = file["path"]
            with (
                storage.open_local(root / path) as source,
                archive.open(path, "w", force_zip64=file["size"] >= zipfile.ZIP64_LIMIT) as target,
            ):
                actual = _digest(source, cancel, target)
            if actual != file["sha256"]:
                raise ValueError(f"A file changed while packing: {path}. Please scan again.")
        archive.writestr(MANIFEST_NAME, manifest)


def _verify_archive(temporary, report, manifest, progress, cancel):
    files = report["files"]
    try:
        with zipfile.ZipFile(temporary, "r") as archive:
            if len(archive.infolist()) != len(files) + 1 or archive.read(MANIFEST_NAME) != manifest:
                raise ValueError("The ZIP manifest could not be verified.")
            for index, file in enumerate(files):
                if progress:
                    progress("Verifying ZIP", len(files), index)
                if cancel and cancel.is_set():
                    raise Cancelled
                with archive.open(file["path"]) as stream:
                    if _digest(stream, cancel) != file["sha256"]:
                        raise ValueError(f"ZIP checksum mismatch: {file['path']}")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ValueError("The ZIP was incomplete and could not be verified.") from exc


def _snapshot(report):
    return [(item["path"], item["size"], item["availability"]) for item in report["files"]]


def create_bundle(folder, destination, *, previous=None, exclude=(), progress=None, cancel=None):
    root = Path(os.path.abspath(Path(folder).expanduser()))
    storage.check_root(root)
    output = Path(os.path.abspath(Path(destination).expanduser()))
    if output.suffix.casefold() != ".zip":
        raise ValueError("Choose a new .zip file for this travel copy.")
    if output.resolve().is_relative_to(root.resolve()):
        raise ValueError("Save the ZIP outside the project so it cannot include itself.")
    if os.path.lexists(output):
        raise ValueError("The ZIP destination already exists. Choose a new filename.")

    report = scan(root, hashes=True, exclude=exclude, progress=progress, cancel=cancel)
    if previous is not None and _snapshot(report) != _snapshot(previous):
        raise ValueError("The folder inventory changed. Rescan and review the new file list first.")
    stats = report["summary"]
    if not stats["files"] or stats["blockers"]:
        raise ValueError("Resolve blockers and choose a nonempty folder before creating a travel ZIP.")
    if (
        stats["unlisted_folders"]
        or stats["local_files"] != stats["files"]
        or report["coverage"]["limit_reached"]
    ):
        raise ValueError(
            "A travel ZIP requires a complete inventory of local files. Check skipped items."
        )
    _check_names(report["files"])
    manifest = json.dumps(report, separators=(",", ":")).encode("utf-8")
    if len(manifest) > MAX_REPORT:
        raise ValueError("The manifest exceeds the verification limit. Use smaller project folders.")

    with tempfile.NamedTemporaryFile(dir=output.parent, prefix=".packready-", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        _write_archive(root, temporary, report, manifest, progress, cancel)
        _verify_archive(temporary, report, manifest, progress, cancel)
        if cancel and cancel.is_set():
            raise Cancelled
        size = temporary.stat().st_size
        if os.name == "nt":
            temporary.rename(output)
        else:
            os.link(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    report["bundle"] = {"name": output.name, "size": size, "verified": len(report["files"])}
    return report
