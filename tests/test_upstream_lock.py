"""Pin, patch-integrity and out-of-tree boundary tests (Lead-owned).

These tests assert the Stage A architecture contract against the committed
lock and the installed environment. They fail closed if the environment falls
back to the public ``nanobot-ai`` release or if upstream source reappears in the
repository.
"""

from __future__ import annotations

import tomllib

from nanoca.bootstrap.lock import SCHEMA, load_lock, read_series, repo_root, sha256_file
from nanoca.bootstrap.verify import FAIL, PASS, verify_pin

REPO_ROOT = repo_root()


def test_lock_pins_exact_upstream() -> None:
    lock = load_lock()
    assert lock.schema == SCHEMA
    assert lock.repository == "https://github.com/HKUDS/nanobot"
    assert lock.tag == "v0.5.0"
    assert lock.commit == "55265dcede0f97d79f2c68ad61aaa6164d4fe9b3"
    assert lock.distribution == "nanobot-ai"
    assert lock.version == "0.5.0"
    assert lock.local_version == "0.5.0+nanoca.1"
    assert lock.integration_mode == "minimal-patch"
    assert lock.entry_point_group == "nanobot.channels"
    assert lock.expected_distribution == "nanobot-ai==0.5.0+nanoca.1"


def test_patch_series_order_and_sha256() -> None:
    lock = load_lock()
    series = read_series(lock.series_path(REPO_ROOT))
    assert series == lock.patch_order
    assert [record.file for record in lock.patches] == list(lock.patch_order)
    assert len(series) == len(set(series))
    for record in lock.patches:
        patch_path = lock.patch_path(REPO_ROOT, record.file)
        assert patch_path.is_file(), f"missing patch {record.file}"
        assert sha256_file(patch_path) == record.sha256


def test_license_and_provenance_retained_unmodified() -> None:
    lock = load_lock()
    for name in lock.license_files:
        path = REPO_ROOT / name
        assert path.is_file()
        assert sha256_file(path) == lock.license_sha256[name]
    readme = REPO_ROOT / lock.upstream_readme
    assert readme.is_file()
    assert sha256_file(readme) == lock.upstream_readme_sha256


def test_no_vendored_upstream_and_exact_dependency() -> None:
    assert not (REPO_ROOT / "nanobot").exists()
    assert not (REPO_ROOT / ".gitmodules").exists()
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    lock = load_lock()
    assert project["name"] == "nanoca"
    assert project["dependencies"] == [f"nanobot-ai=={lock.local_version}"]
    assert project["entry-points"]["nanobot.channels"] == {
        "nanoca_fixture": "nanoca.channels.fixture.plugin:PLUGIN",
    }


def test_verify_pin_reports_installed_patched_distribution() -> None:
    report = verify_pin(REPO_ROOT)
    failed = [check for check in report["checks"] if check["status"] == FAIL]
    assert report["ok"], f"failed checks: {failed}"
    checks = {check["id"]: check for check in report["checks"]}
    # In the NanoCA test environment the patched wheel and NanoCA are installed.
    for required in (
        "distribution.installed",
        "distribution.import",
        "source.no_vendored_upstream",
        "patches.files",
    ):
        assert checks[required]["status"] == PASS, checks[required]
