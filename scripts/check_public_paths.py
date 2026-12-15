#!/usr/bin/env python3
"""Scan tracked public files for local absolute paths and sanitize evidence text.

NanoCA is a public repository.  Verification evidence is generated on developer
machines, so absolute paths in evidence (workspace, build root, evidence root,
user profile, temp directory) are replaced with stable placeholders:

    $WORKSPACE, $BUILD_ROOT, $EVIDENCE_ROOT, $HOME, $TEMP

No account name or machine-specific path is hard-coded here.  The scanner uses
generic path-shape patterns, and the sanitizer maps the concrete roots supplied
by the caller.  The module is importable (used by ``scripts/verify.py``) and
runnable as a standalone check:

    python scripts/check_public_paths.py --root .
    python scripts/check_public_paths.py --root . --term <local-account>
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterable

# ---------------------------------------------------------------------------
# scanning
# ---------------------------------------------------------------------------

# Path segments are assembled at runtime so this file never contains a literal
# local-path prefix (the scanner must not flag its own source).
_SLASH = "/"
_HOME_DIR = _SLASH + "home"
_USERS_DIR = _SLASH + "Users"
_MNT_DIR = _SLASH + "mnt"

#: Generic path shapes that must not appear in public tracked files.
SCAN_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("windows-user-profile", re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+", re.IGNORECASE)),
    ("wsl-windows-profile", re.compile(_MNT_DIR + r"/[A-Za-z]" + _USERS_DIR + r"/[A-Za-z0-9._~-]+", re.IGNORECASE)),
    ("posix-home", re.compile(r"(?<![A-Za-z0-9._-])" + _HOME_DIR + r"/[A-Za-z0-9._~-]+")),
    ("macos-home", re.compile(r"(?<![A-Za-z0-9._-])" + _USERS_DIR + r"/[A-Za-z0-9._~-]+")),
    ("file-uri-local", re.compile(r"file:///(?:[A-Za-z]:|" + _HOME_DIR + r"/|" + _USERS_DIR + r"/|" + _MNT_DIR + r"/)", re.IGNORECASE)),
    ("short-profile", re.compile(r"Users[\\/]+[A-Za-z0-9_]+~1", re.IGNORECASE)),
]


def decode_text(data: bytes) -> tuple[str, str] | None:
    """Decode tracked bytes as UTF-8 or BOM-marked UTF-16; ``None`` if binary."""
    if data.startswith(b"\xff\xfe"):
        try:
            return data[2:].decode("utf-16-le"), "utf-16-le"
        except UnicodeDecodeError:
            return None
    if data.startswith(b"\xfe\xff"):
        try:
            return data[2:].decode("utf-16-be"), "utf-16-be"
        except UnicodeDecodeError:
            return None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if "\x00" in text:
        return None
    return text, "utf-8"


def encode_text(text: str, kind: str) -> bytes:
    if kind == "utf-16-le":
        return b"\xff\xfe" + text.encode("utf-16-le")
    if kind == "utf-16-be":
        return b"\xfe\xff" + text.encode("utf-16-be")
    return text.encode("utf-8")


def scan_patterns(extra_terms: Iterable[str] = ()) -> list[tuple[str, re.Pattern[str]]]:
    patterns = list(SCAN_PATTERNS)
    for term in extra_terms:
        if term:
            patterns.append((f"term:{term}", re.compile(re.escape(term), re.IGNORECASE)))
    return patterns


def scan_text(
    text: str,
    patterns: list[tuple[str, re.Pattern[str]]],
    *,
    max_per_pattern: int = 3,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    lines = text.splitlines()
    for name, pattern in patterns:
        count = 0
        for lineno, line in enumerate(lines, 1):
            match = pattern.search(line)
            if not match:
                continue
            start = max(match.start() - 24, 0)
            end = min(match.end() + 24, len(line))
            findings.append(
                {
                    "pattern": name,
                    "line": lineno,
                    "match": match.group(0),
                    "context": line[start:end],
                }
            )
            count += 1
            if count >= max_per_pattern:
                break
    return findings


def tracked_files(root: Path) -> list[str]:
    proc = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        capture_output=True,
        check=True,
    )
    return [raw.decode("utf-8") for raw in proc.stdout.split(b"\x00") if raw]


def scan_tracked_paths(root: Path, extra_terms: Iterable[str] = ()) -> dict[str, Any]:
    """Scan every tracked file in ``root`` for local absolute paths."""
    root = root.resolve()
    patterns = scan_patterns(extra_terms)
    paths = tracked_files(root)
    scanned = 0
    findings: list[dict[str, Any]] = []
    for rel in paths:
        path = root / rel
        if not path.is_file():
            continue
        scanned += 1
        data = path.read_bytes()
        decoded = decode_text(data)
        text = decoded[0] if decoded is not None else data.decode("latin-1")
        for finding in scan_text(text, patterns):
            finding["file"] = rel
            findings.append(finding)
    return {
        "schema": "nanoca.public-path-scan/v1",
        "ok": not findings,
        "filesScanned": scanned,
        "patterns": [name for name, _ in patterns],
        "findings": findings,
    }


# ---------------------------------------------------------------------------
# sanitization
# ---------------------------------------------------------------------------


def _path_regex(path: str) -> re.Pattern[str]:
    """Regex matching an absolute path with either separator and optional file URI."""
    normalized = path.replace("\\", "/").rstrip("/")
    posix = normalized.startswith("/")
    parts = [re.escape(part) for part in normalized.split("/") if part]
    sep = r"[\\/]+"
    core = sep.join(parts)
    if posix:
        core = sep + core
        prefix = r"(?:file://)?"
    else:
        prefix = r"(?:file:///)?"
    return re.compile(prefix + core, re.IGNORECASE)


#: Generic fallbacks applied after the concrete roots.
GENERIC_RULES: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"(?:file:///)?[A-Za-z]:[\\/]+Users[\\/]+[^\\/:\s\"'`),;\]]+[\\/]+AppData[\\/]+Local[\\/]+Temp",
            re.IGNORECASE,
        ),
        "$TEMP",
    ),
    (
        re.compile(
            r"(?:file:///)?[A-Za-z]:[\\/]+Users[\\/]+[^\\/:\s\"'`),;\]]+",
            re.IGNORECASE,
        ),
        "$HOME",
    ),
    (
        re.compile(
            r"(?:file://)?(?:"
            + _MNT_DIR
            + r"/[A-Za-z]"
            + _USERS_DIR
            + r"/[^/\s\"'`),;\]]+|"
            + _HOME_DIR
            + r"/[^/\s\"'`),;\]]+|"
            + _USERS_DIR
            + r"/[^/\s\"'`),;\]]+)",
            re.IGNORECASE,
        ),
        "$HOME",
    ),
    (
        re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+[A-Za-z0-9_]+~1", re.IGNORECASE),
        "$HOME",
    ),
]


def _build_rules(
    *,
    workspace: Path | str | None = None,
    build_root: Path | str | None = None,
    evidence_root: Path | str | None = None,
    home: Path | str | None = None,
    temp: Path | str | None = None,
) -> list[tuple[re.Pattern[str], str]]:
    roots: list[tuple[str, str]] = []
    if evidence_root:
        roots.append((str(evidence_root), "$EVIDENCE_ROOT"))
    if build_root:
        roots.append((str(build_root), "$BUILD_ROOT"))
    if workspace:
        roots.append((str(workspace), "$WORKSPACE"))
    if temp:
        roots.append((str(temp), "$TEMP"))
    if home:
        roots.append((str(home), "$HOME"))
    roots.sort(key=lambda item: len(item[0]), reverse=True)
    return [(_path_regex(path), placeholder) for path, placeholder in roots]


def sanitize_text(
    text: str,
    *,
    workspace: Path | str | None = None,
    build_root: Path | str | None = None,
    evidence_root: Path | str | None = None,
    home: Path | str | None = None,
    temp: Path | str | None = None,
    extra_terms: Iterable[tuple[str, str]] = (),
) -> str:
    """Replace local absolute paths with stable placeholders."""
    rules = _build_rules(
        workspace=workspace,
        build_root=build_root,
        evidence_root=evidence_root,
        home=home,
        temp=temp,
    )
    for pattern, placeholder in rules:
        text = pattern.sub(placeholder, text)
    for pattern, placeholder in GENERIC_RULES:
        text = pattern.sub(placeholder, text)
    for term, placeholder in extra_terms:
        text = re.sub(re.escape(term), placeholder, text, flags=re.IGNORECASE)
    return text


def sanitize_bytes(
    data: bytes,
    **kwargs: Any,
) -> bytes:
    """Sanitize a file's bytes, preserving UTF-8/UTF-16 encoding."""
    decoded = decode_text(data)
    if decoded is None:
        return data
    text, kind = decoded
    return encode_text(sanitize_text(text, **kwargs), kind)


def default_roots(root: Path) -> dict[str, str]:
    """Best-effort current roots for CLI sanitization."""
    home = str(Path.home())
    return {
        "workspace": str(root.resolve()),
        "home": home,
        "temp": tempfile.gettempdir(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan tracked files for local absolute paths")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--json", type=Path, default=None, help="write the scan report to a file")
    parser.add_argument("--term", action="append", default=[], help="additional literal term to flag")
    args = parser.parse_args(argv)

    report = scan_tracked_paths(args.root, args.term)
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(text, encoding="utf-8")
    print(
        f"public-path scan: files={report['filesScanned']} findings={len(report['findings'])} "
        f"ok={report['ok']}"
    )
    for finding in report["findings"][:50]:
        print(
            f"{finding['file']}:{finding['line']}: {finding['pattern']} "
            f"match={finding['match']!r}"
        )
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
