"""Resolve dependencies against a closed inventory, never against arbitrary paths."""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from .readers import Reference


@dataclass(frozen=True)
class Result:
    kind: str
    target: str
    hint: str = ""


def _masked_local(value: str) -> str:
    # Omit private absolute directory names from exported reports.
    prefix = ""
    if re.match(r"^[A-Za-z]:/", value):
        prefix = value[:2] + "/"
    elif value.startswith("//"):
        prefix = "Network/"
    return f"{prefix}…/{posixpath.basename(value.rstrip('/')) or 'folder'}"


def _remote(value: str) -> str:
    try:
        url = urlsplit(value)
        if not url.hostname:
            return "Remote resource"
        tail = posixpath.basename(url.path)
        return f"{url.hostname}/…/{tail}" if tail else url.hostname
    except ValueError:
        return "Remote resource"


def _web_base(source: str, href: str) -> str | None:
    if not re.fullmatch(r"(?:[\w. ~-]+/)+", href):
        return None
    folder = posixpath.normpath(posixpath.join(posixpath.dirname(source), href))
    if folder == ".." or folder.startswith("../"):
        return None
    return folder


class Index:
    def __init__(self, paths: set[str], directories: set[str], skipped: set[str]):
        self.paths = paths
        self.directories = directories
        self.skipped = skipped
        self.folded: dict[str, list[str]] = defaultdict(list)
        self.filenames: dict[str, list[str]] = defaultdict(list)
        for path in sorted(paths | directories):
            self.folded[path.casefold()].append(path)
            if path in paths:
                self.filenames[posixpath.basename(path).casefold()].append(path)

    def _skipped_ancestor(self, path: str) -> str | None:
        while path and path != ".":
            if path in self.skipped:
                return path
            path = posixpath.dirname(path)
        return None

    def _project_base(self, source: str) -> str:
        folder = posixpath.dirname(source)
        while folder:
            if posixpath.join(folder, "project.godot") in self.paths:
                return folder
            folder = posixpath.dirname(folder)
        return ""

    def _possible_copy(self, target: str) -> str:
        matches = self.filenames.get(posixpath.basename(target).casefold(), [])
        if len(matches) == 1:
            return f"Same filename elsewhere in the project: {matches[0]}. Check it before relinking."
        if len(matches) > 1:
            return (
                f"{len(matches)} possible matches by filename, including "
                + " and ".join(matches[:2])
                + "."
            )
        return ""

    def _wiki(self, target: str, source: str) -> Result:
        base = posixpath.dirname(source)
        names = [target] if target.lower().endswith(".md") else [target, target + ".md"]
        for value in names:
            candidates = [posixpath.normpath(posixpath.join(base, value)), posixpath.normpath(value)]
            for candidate in candidates:
                if candidate in self.paths:
                    return Result("resolved", candidate)
        if "/" not in target:
            matches = sorted({path for name in names for path in self.filenames[name.casefold()]})
            if len(matches) > 1:
                return Result("ambiguous", target, f"{len(matches)} files share this name.")
            if len(matches) == 1:
                name = posixpath.basename(matches[0])
                if name not in names:
                    return Result("case", target, f"On disk: {matches[0]}")
                return Result("resolved", matches[0])
        for name in names:
            for candidate in (posixpath.normpath(posixpath.join(base, name)), posixpath.normpath(name)):
                result = self._lookup(candidate, link=False)
                if result.kind != "missing":
                    return result
        return Result("missing", target, self._possible_copy(target))

    def _lookup(self, path: str, *, link: bool) -> Result:
        if path in self.paths:
            return Result("resolved", path)
        if path in self.directories:
            return Result("resolved" if link else "directory", path)
        versions = self.folded.get(path.casefold(), [])
        if len(versions) == 1:
            return Result("case", path, f"On disk: {versions[0]}")
        if len(versions) > 1:
            return Result("ambiguous", path, "Several filenames differ only by case.")
        skipped = self._skipped_ancestor(path)
        if skipped:
            return Result("excluded", skipped)
        return Result("missing", path, self._possible_copy(path))

    def resolve(self, source: str, ref: Reference) -> Result | None:
        value = ref.target.strip()
        if ref.kind == "base":
            return Result("base", source) if _web_base(source, value) is None else None
        if not value or value.startswith("#"):
            return None
        if ref.kind == "wavefront_options":
            return Result("wavefront_options", source)
        if ref.kind == "missing_attachment":
            return Result("attachment", value)
        if ref.kind == "missing_media":
            return Result("media", f"{source} → {posixpath.basename(value)}")
        lower = value.lower()
        if lower.startswith(("data:", "mailto:", "tel:", "javascript:", "about:", "blob:")):
            return None
        if (value.startswith("//") and ref.kind != "path") or lower.startswith(
            ("https:", "http:", "ftp:", "ftps:", "s3:", "gs:", "rtsp:")
        ):
            return Result("navigation" if ref.kind == "link" else "remote", _remote(value))
        if ref.kind != "path" or lower.startswith("file:"):
            value = unquote(value.split("#", 1)[0].split("?", 1)[0])
        if not value:
            return None
        value = value.replace("\\", "/")
        if lower.startswith("file:"):
            return Result("external", _masked_local(value[5:].lstrip("/")), self._possible_copy(value))
        if value.startswith("/") or re.match(r"^[A-Za-z]:", value):
            return Result("external", _masked_local(value), self._possible_copy(value))
        if re.match(r"^[A-Za-z][\w+.-]*:", value) or "\x00" in value:
            return Result("dynamic", source)
        if any(token in value for token in ("{{", "}}", "${", "<%", "$(", "*", "%0")):
            return Result("dynamic", source)
        base = posixpath.dirname(source)
        if ref.web_base:
            base = _web_base(source, ref.web_base) or base
        if ref.kind == "root":
            base = ""
        elif ref.kind == "godot":
            base = self._project_base(source)
        path = posixpath.normpath(posixpath.join(base, value))
        if path == ".." or path.startswith("../"):
            return Result("external", _masked_local(value), self._possible_copy(value))
        if ref.kind == "wiki":
            return self._wiki(value, source)
        return self._lookup(path, link=ref.kind == "link")
