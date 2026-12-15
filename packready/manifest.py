"""Compare a fresh local inventory to a report, without opening paths from the report."""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import storage
from .scanner import MAX_ENTRIES, scan

MAX_REPORT = 128 * 1024 * 1024


def _expected(report: dict) -> dict[str, str]:
    if not isinstance(report, dict) or report.get("schema") != 1:
        raise ValueError("Choose a PackReady JSON report with schema 1.")
    coverage = report.get("coverage")
    if not isinstance(coverage, dict) or coverage.get("hashed") is not True:
        raise ValueError("Create the reference report with scan --hash --json first.")
    summary = report.get("summary")
    if not isinstance(summary, dict):
        raise ValueError("The reference report has no file summary.")
    if coverage.get("limit_reached") or summary.get("unlisted_folders"):
        raise ValueError("The reference scan was incomplete. Scan a fully local folder again.")
    files = report.get("files")
    if not isinstance(files, list) or not files or len(files) > MAX_ENTRIES:
        raise ValueError("The reference report needs a nonempty file inventory within the scan limit.")
    if summary.get("files") != len(files):
        raise ValueError("The reference report has an inconsistent file count.")
    expected = {}
    for item in files:
        if not isinstance(item, dict):
            raise ValueError("Invalid file record.")
        path, digest = item.get("path"), item.get("sha256")
        if not isinstance(path, str) or not path or path in expected:
            raise ValueError("The reference report contains an invalid or duplicate filename.")
        if (
            item.get("availability") != "local"
            or not isinstance(digest, str)
            or not re.fullmatch(r"[0-9a-f]{64}", digest)
        ):
            raise ValueError(
                "Every listed file needs a local SHA-256 digest. Resolve offline files first."
            )
        expected[path] = digest
    return expected


def read_report(path: Path) -> dict:
    with storage.open_local(path.absolute()) as stream:
        raw = stream.read(MAX_REPORT + 1)
    if len(raw) > MAX_REPORT:
        raise ValueError("The JSON report exceeds the 128 MiB import limit.")
    try:
        return json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Cannot parse the JSON report.") from exc


def verify(folder: Path, report: dict, *, exclude=(), progress=None, cancel=None) -> dict:
    expected = _expected(report)
    # Only command-line exclusions can affect the new scan. Never import rules from a manifest.
    current = scan(folder, hashes=True, exclude=exclude, progress=progress, cancel=cancel)
    observed = {item["path"]: item.get("sha256") for item in current["files"]}
    matched = sum(observed.get(path) == digest for path, digest in expected.items())
    shared = observed.keys() & expected.keys()
    changed = sorted(path for path in shared if observed[path] and observed[path] != expected[path])
    missing = sorted(expected.keys() - observed.keys())
    extra = sorted(observed.keys() - expected.keys())
    unknown = sorted(path for path, digest in observed.items() if not digest)
    partial = current["coverage"]["limit_reached"] or bool(current["summary"]["unlisted_folders"])
    return {
        "match": not (changed or missing or extra or unknown or partial),
        "matched": matched,
        "expected": len(expected),
        "changed": changed,
        "missing": missing,
        "extra": extra,
        "unverified": unknown,
        "partial": partial,
        "readiness": current["status"],
    }
