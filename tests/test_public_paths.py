"""Public-path hygiene tests (Lead-owned).

These tests exercise the generic scanner/sanitizer used for public evidence and
assert that the committed tree contains no local absolute paths.  The path
samples are assembled at runtime so this file does not itself contain a local
path prefix.
"""

from __future__ import annotations

import sys
from pathlib import Path

from nanoca.bootstrap.lock import repo_root

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_public_paths import sanitize_text, scan_patterns, scan_text, scan_tracked_paths  # noqa: E402

REPO_ROOT = repo_root()


def test_scan_detects_local_path_shapes() -> None:
    sep = "\\"
    win_path = "D:" + sep + "Users" + sep + "example-user" + sep + "repo"
    posix_path = "/" + "home" + "/example-user/project"
    wsl_path = "/" + "mnt" + "/c/" + "Users" + "/example-user/work"
    uri = "file:///" + "C" + ":/" + "Users" + "/example-user/a.whl"
    text = f"win={win_path}\nposix={posix_path}\nwsl={wsl_path}\nuri={uri}\n"
    names = {finding["pattern"] for finding in scan_text(text, scan_patterns())}
    assert "windows-user-profile" in names
    assert "posix-home" in names
    assert "wsl-windows-profile" in names
    assert "file-uri-local" in names


def test_sanitize_text_uses_stable_placeholders() -> None:
    sep = "\\"
    home = "C:" + sep + "Users" + sep + "example-user"
    workspace = home + sep + "repo"
    build_root = home + sep + "AppData" + sep + "Local" + sep + "Temp" + sep + "nanoca-build"
    evidence_root = home + sep + "evidence"
    temp = home + sep + "AppData" + sep + "Local" + sep + "Temp"
    text = (
        f"lock={workspace}{sep}upstream{sep}nanobot.lock\n"
        f"build={build_root}{sep}dist{sep}nanobot.whl\n"
        f"evidence={evidence_root}{sep}logs\n"
        f"tmp={temp}{sep}scratch.txt\n"
        f"home={home}\n"
    )
    sanitized = sanitize_text(
        text,
        workspace=workspace,
        build_root=build_root,
        evidence_root=evidence_root,
        home=home,
        temp=temp,
    )
    assert "$WORKSPACE" in sanitized
    assert "$BUILD_ROOT" in sanitized
    assert "$EVIDENCE_ROOT" in sanitized
    assert "$TEMP" in sanitized
    assert "$HOME" in sanitized
    assert scan_text(sanitized, scan_patterns()) == []


def test_tracked_files_have_no_public_path_leaks() -> None:
    report = scan_tracked_paths(REPO_ROOT)
    assert report["ok"], report["findings"]
    assert report["filesScanned"] > 0
