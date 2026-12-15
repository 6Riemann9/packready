"""Read directory metadata first. Never intentionally read a flagged placeholder."""

from __future__ import annotations

import ctypes
import os
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

OFFLINE = 0x1000
RECALL_ON_OPEN = 0x40000
RECALL_ON_DATA_ACCESS = 0x400000
REPARSE_POINT = 0x400
DIRECTORY = 0x10
CLOUD_TAG = 0x9000001A
PLACEHOLDER_PARTIAL = 0x10
PLACEHOLDER_PARTIALLY_ON_DISK = 0x20


@dataclass(frozen=True)
class Entry:
    name: str
    directory: bool
    size: int | None
    availability: str


def windows_availability(attributes: int, tag: int = 0, state: int | None = None) -> str:
    """Decide from enumeration metadata, without opening the file for content."""
    if attributes & (OFFLINE | RECALL_ON_OPEN | RECALL_ON_DATA_ACCESS):
        return "cloud"
    if not attributes & REPARSE_POINT:
        return "local"
    # IO_REPARSE_TAG_CLOUD and its provider-specific variants share this mask.
    if tag & 0xFFFF0FFF != CLOUD_TAG:
        return "link"
    if state is None or state == 0xFFFFFFFF:
        return "unknown"
    if state & (PLACEHOLDER_PARTIAL | PLACEHOLDER_PARTIALLY_ON_DISK):
        return "cloud"
    return "local" if state & 1 else "unknown"


if os.name == "nt":
    from ctypes import wintypes as wt

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _find_first = _kernel.FindFirstFileW
    _find_first.argtypes = [wt.LPCWSTR, ctypes.POINTER(wt.WIN32_FIND_DATAW)]
    _find_first.restype = wt.HANDLE
    _find_next = _kernel.FindNextFileW
    _find_next.argtypes = [wt.HANDLE, ctypes.POINTER(wt.WIN32_FIND_DATAW)]
    _find_next.restype = wt.BOOL
    _close = _kernel.FindClose
    _close.argtypes = [wt.HANDLE]
    _close.restype = wt.BOOL
    _drive_type = _kernel.GetDriveTypeW
    _drive_type.argtypes = [wt.LPCWSTR]
    _drive_type.restype = wt.UINT
    try:
        _cloud_state = ctypes.WinDLL("CldApi").CfGetPlaceholderStateFromAttributeTag
        _cloud_state.argtypes = [wt.DWORD, wt.DWORD]
        _cloud_state.restype = wt.DWORD
    except (AttributeError, OSError):
        _cloud_state = None


def _windows_entries(pattern: str, *, allow_empty: bool = False) -> Iterator[Entry]:
    data = wt.WIN32_FIND_DATAW()
    handle = _find_first(pattern, ctypes.byref(data))
    if handle == wt.HANDLE(-1).value:
        error = ctypes.get_last_error()
        if allow_empty and error == 2:  # An empty directory may have no matches.
            return
        raise ctypes.WinError(error)
    try:
        while True:
            if data.cFileName not in {".", ".."}:
                flags = data.dwFileAttributes
                tag = data.dwReserved0 if flags & REPARSE_POINT else 0
                state = _cloud_state(flags, tag) if tag and _cloud_state else None
                directory = bool(flags & DIRECTORY)
                size = None if directory else (data.nFileSizeHigh << 32) + data.nFileSizeLow
                yield Entry(data.cFileName, directory, size, windows_availability(flags, tag, state))
            if not _find_next(handle, ctypes.byref(data)):
                error = ctypes.get_last_error()
                if error != 18:  # ERROR_NO_MORE_FILES
                    raise ctypes.WinError(error)
                break
    finally:
        _close(handle)


def _posix_entry(name: str, info: os.stat_result) -> Entry:
    if stat.S_ISLNK(info.st_mode):
        return Entry(name, False, None, "link")
    if stat.S_ISDIR(info.st_mode):
        return Entry(name, True, None, "local")
    if stat.S_ISREG(info.st_mode):
        return Entry(name, False, info.st_size, "local")
    return Entry(name, False, None, "unknown")


def children(folder: Path) -> Iterator[Entry]:
    if os.name == "nt":
        yield from _windows_entries(str(folder / "*"), allow_empty=True)
        return
    with os.scandir(folder) as entries:
        for item in entries:
            try:
                yield _posix_entry(item.name, item.stat(follow_symlinks=False))
            except OSError:
                yield Entry(item.name, False, None, "unknown")


def inspect_path(path: Path) -> Entry:
    if os.name == "nt":
        if any(char in path.name for char in "?*"):
            raise ValueError("Select a folder without wildcards.")
        matches = _windows_entries(str(path))
        try:
            return next(matches)
        finally:
            matches.close()
    return _posix_entry(path.name, path.lstat())


def check_root(path: Path) -> str:
    """Reject network drives, volume roots and unresolved directory entries."""
    if path == path.parent:
        raise ValueError("Choose a project folder inside the drive.")
    if os.name == "nt":
        if path.drive.startswith("\\\\") or _drive_type(path.anchor) == 4:
            raise ValueError("Choose a local project folder. Network drives are outside this scan.")
        drive = "removable" if _drive_type(path.anchor) == 2 else "local"
    else:
        drive = "local"
    try:
        entry = inspect_path(path)
    except OSError as exc:
        raise ValueError("Cannot read that project folder. Check the location and permissions.") from exc
    if entry.availability == "cloud":
        raise ValueError("Make this folder available offline, wait for sync, then scan again.")
    if not entry.directory or entry.availability != "local":
        raise ValueError("Choose a real, local project directory. Links and special files are skipped.")
    return drive


def open_local(path: Path):
    """Recheck before reading and refuse special files, including FIFO inputs."""
    entry = inspect_path(path)
    if entry.directory or entry.availability != "local":
        raise OSError("The file is no longer available locally.")

    def opener(filename, flags):
        return os.open(filename, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))

    stream = open(path, "rb", opener=opener)
    try:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise OSError("A project file changed type.")
    except BaseException:
        stream.close()
        raise
    return stream
