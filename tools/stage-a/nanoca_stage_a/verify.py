"""Verify the NanoCA upstream pin, patch integrity and repository boundaries.

This module is intentionally independent of Nanobot at import time: it only
inspects repository files, the lock and (when installed) distribution metadata
and the imported ``nanobot`` package path. It never modifies the environment.
"""

from __future__ import annotations

import importlib
import importlib.metadata as importlib_metadata
import platform
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .lock import (
    LOCK_RELATIVE_PATH,
    SCHEMA,
    UpstreamLock,
    load_lock,
    read_series,
    repo_root,
    sha256_file,
)

PASS = "PASS"
FAIL = "FAIL"
SKIPPED = "SKIPPED"
UNKNOWN = "UNKNOWN"

_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")

#: Paths that would indicate the Nanobot source tree was vendored back in.
VENDORED_UPSTREAM_MARKERS = (
    "nanobot/__init__.py",
    "nanobot/nanobot.py",
    "nanobot/agent/loop.py",
    "nanobot/channels/manager.py",
    "conftest.py",
    "hatch_build.py",
)


@dataclass(frozen=True)
class Check:
    id: str
    status: str
    detail: str
    evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "status": self.status,
            "detail": self.detail,
            "evidence": list(self.evidence),
        }


def _rel(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except (ValueError, OSError):
        return str(path)


def _project_name(root: Path) -> str | None:
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return None
    import tomllib

    try:
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except Exception:
        return None
    project = data.get("project")
    if not isinstance(project, dict):
        return None
    name = project.get("name")
    return name if isinstance(name, str) else None


def _check_lock(lock: UpstreamLock) -> list[Check]:
    checks: list[Check] = []
    checks.append(
        Check(
            "lock.schema",
            PASS if lock.schema == SCHEMA else FAIL,
            f"schema={lock.schema} expected={SCHEMA}",
        )
    )
    upstream_ok = bool(
        _COMMIT_RE.fullmatch(lock.commit)
        and lock.tag
        and lock.distribution == "nanobot-ai"
        and lock.version
        and lock.repository.startswith("https://github.com/")
    )
    checks.append(
        Check(
            "lock.upstream_pin",
            PASS if upstream_ok else FAIL,
            (
                f"repository={lock.repository} tag={lock.tag} commit={lock.commit} "
                f"distribution={lock.distribution} version={lock.version}"
            ),
        )
    )
    if lock.integration_mode == "minimal-patch":
        mode_ok = bool(lock.patches) and "+" in lock.local_version
    elif lock.integration_mode in {"public-extension", "local-shim"}:
        mode_ok = not lock.patches
    else:
        mode_ok = False
    checks.append(
        Check(
            "lock.integration_mode",
            PASS if mode_ok else FAIL,
            (
                f"mode={lock.integration_mode} local_version={lock.local_version} "
                f"patches={len(lock.patches)}"
            ),
            [
                f"expected_distribution={lock.expected_distribution}",
                f"entry_point_group={lock.entry_point_group}",
            ],
        )
    )
    return checks


def _check_toolchain(lock: UpstreamLock) -> list[Check]:
    toolchain = lock.toolchain
    build = toolchain.build
    required_build = ("hatchling", "filelock", "loguru")
    ok = bool(
        toolchain.python
        and toolchain.uv
        and toolchain.pytest
        and toolchain.pytest_asyncio
        and toolchain.lark_oapi
        and all(name in build for name in required_build)
    )
    return [
        Check(
            "lock.toolchain",
            PASS if ok else FAIL,
            (
                f"python={toolchain.python} uv={toolchain.uv} "
                f"hatchling={build.get('hatchling')} filelock={build.get('filelock')} "
                f"loguru={build.get('loguru')} build_packages={sorted(build)} "
                f"windows_only={sorted(toolchain.build_windows)} "
                f"pytest={toolchain.pytest} pytest-asyncio={toolchain.pytest_asyncio} "
                f"lark-oapi={toolchain.lark_oapi}"
            ),
            ["upstream/nanobot.lock#toolchain"],
        )
    ]


def _check_patches(root: Path, lock: UpstreamLock) -> list[Check]:
    checks: list[Check] = []
    series_path = lock.series_path(root)
    series = read_series(series_path) if series_path.is_file() else ()
    order_match = bool(series) and series == lock.patch_order
    checks.append(
        Check(
            "patches.series",
            PASS if order_match else FAIL,
            f"series={list(series)} lock.order={list(lock.patch_order)}",
            [_rel(root, series_path)],
        )
    )

    entries = {record.file: record for record in lock.patches}
    ordered_files = [record.file for record in lock.patches]
    order_ok = ordered_files == list(lock.patch_order)
    missing: list[str] = []
    mismatched: list[str] = []
    evidence: list[str] = []
    for filename in lock.patch_order:
        record = entries.get(filename)
        if record is None:
            missing.append(filename)
            continue
        patch_path = lock.patch_path(root, filename)
        if not patch_path.is_file():
            missing.append(filename)
            continue
        actual = sha256_file(patch_path)
        evidence.append(f"{_rel(root, patch_path)} SHA-256={actual}")
        if actual != record.sha256:
            mismatched.append(filename)
    checks.append(
        Check(
            "patches.files",
            PASS if order_ok and not missing and not mismatched else FAIL,
            (
                f"order_ok={order_ok} missing={missing} sha256_mismatched={mismatched} "
                f"count={len(lock.patch_order)}"
            ),
            evidence,
        )
    )
    return checks


def _check_retained(root: Path, lock: UpstreamLock) -> list[Check]:
    checks: list[Check] = []
    missing: list[str] = []
    mismatched: list[str] = []
    evidence: list[str] = []
    for name in lock.license_files:
        path = root / name
        if not path.is_file() or path.stat().st_size == 0:
            missing.append(name)
            continue
        actual = sha256_file(path)
        expected = lock.license_sha256.get(name)
        evidence.append(f"{name} SHA-256={actual}")
        if expected is not None and actual != expected:
            mismatched.append(name)
    checks.append(
        Check(
            "license.retained",
            PASS if not missing and not mismatched else FAIL,
            f"files={list(lock.license_files)} missing={missing} sha256_mismatched={mismatched}",
            evidence,
        )
    )

    readme = root / lock.upstream_readme
    readme_ok = readme.is_file() and sha256_file(readme) == lock.upstream_readme_sha256
    checks.append(
        Check(
            "provenance.upstream_readme",
            PASS if readme_ok else FAIL,
            f"path={lock.upstream_readme} sha256_expected={lock.upstream_readme_sha256}",
            [_rel(root, readme)],
        )
    )
    return checks


def _check_no_vendored_upstream(root: Path) -> list[Check]:
    present = [marker for marker in VENDORED_UPSTREAM_MARKERS if (root / marker).exists()]
    vendored_dirs = [
        name
        for name in ("nanobot", "webui", "tui", "packages", "verification")
        if (root / name).is_dir()
    ]
    submodule = (root / ".gitmodules").exists()
    project_name = _project_name(root)
    project_ok = project_name == "nanoca"
    ok = not present and not vendored_dirs and not submodule and project_ok
    checks = [
        Check(
            "source.no_vendored_upstream",
            PASS if ok else FAIL,
            (
                f"markers_present={present} vendored_dirs={vendored_dirs} "
                f"gitmodules={submodule} pyproject.name={project_name}"
            ),
            [f"{LOCK_RELATIVE_PATH.as_posix()}"],
        )
    ]
    return checks


def _check_installed(root: Path, lock: UpstreamLock) -> list[Check]:
    checks: list[Check] = []
    try:
        installed = importlib_metadata.version(lock.distribution)
    except importlib_metadata.PackageNotFoundError:
        checks.append(
            Check(
                "distribution.installed",
                FAIL,
                f"{lock.distribution} is not installed; expected {lock.expected_distribution}",
            )
        )
    else:
        checks.append(
            Check(
                "distribution.installed",
                PASS if installed == lock.local_version else FAIL,
                f"installed={installed} expected={lock.local_version}",
                [f"{lock.distribution}=={installed}"],
            )
        )

    try:
        nanobot = importlib.import_module("nanobot")
    except Exception as exc:  # noqa: BLE001 - report import state, do not crash
        checks.append(
            Check("distribution.import", FAIL, f"import nanobot failed: {type(exc).__name__}: {exc}")
        )
        return checks
    module_file = str(getattr(nanobot, "__file__", "") or "")
    resolved = Path(module_file).resolve() if module_file else None
    inside_repo = False
    if resolved is not None:
        try:
            resolved.relative_to(root.resolve())
            inside_repo = True
        except ValueError:
            inside_repo = False
    version_value = str(getattr(nanobot, "__version__", "") or "")
    import_ok = resolved is not None and not inside_repo
    checks.append(
        Check(
            "distribution.import",
            PASS if import_ok else FAIL,
            (
                f"module={module_file or '<unknown>'} inside_repo={inside_repo} "
                f"nanobot.__version__={version_value or '<missing>'}"
            ),
            [module_file] if module_file else [],
        )
    )

    has_entry_point_group = hasattr(importlib_metadata, "entry_points")
    if not has_entry_point_group:
        checks.append(
            Check(
                "entry_point.registration",
                UNKNOWN,
                "importlib.metadata.entry_points is unavailable on this interpreter",
            )
        )
        return checks
    try:
        eps = importlib_metadata.entry_points(group=lock.entry_point_group)
        names = sorted(ep.name for ep in eps)
    except Exception as exc:  # noqa: BLE001
        checks.append(
            Check(
                "entry_point.registration",
                FAIL,
                f"could not read entry point group {lock.entry_point_group}: {exc}",
            )
        )
        return checks
    try:
        fixture_installed = importlib_metadata.version("nanoca-fixture")
    except importlib_metadata.PackageNotFoundError:
        checks.append(
            Check(
                "entry_point.registration",
                FAIL,
                "nanoca-fixture test distribution is not installed; fixture entry point cannot be verified",
                [f"group={lock.entry_point_group}", "distribution=nanoca-fixture"],
            )
        )
    else:
        fixture_eps = [ep for ep in eps if ep.name == "nanoca_fixture"]
        fixture_dist_name = None
        if fixture_eps and fixture_eps[0].dist is not None:
            fixture_dist_name = fixture_eps[0].dist.metadata.get("Name")
        normalized_dist_name = (
            fixture_dist_name.lower().replace("_", "-")
            if isinstance(fixture_dist_name, str)
            else None
        )
        fixture_present = bool(fixture_eps) and normalized_dist_name == "nanoca-fixture"
        checks.append(
            Check(
                "entry_point.registration",
                PASS if fixture_present else FAIL,
                (
                    f"nanoca-fixture=={fixture_installed} group={lock.entry_point_group} "
                    f"names={names} entry_point_distribution={fixture_dist_name!r}"
                ),
                [f"{lock.entry_point_group} -> {name}" for name in names],
            )
        )
    return checks


def verify_pin(root: Path | None = None) -> dict[str, Any]:
    """Run the pin/boundary verification and return a JSON-serializable report."""
    repo = (root or repo_root()).resolve()
    lock_path = repo / LOCK_RELATIVE_PATH
    checks: list[Check] = []
    if not lock_path.is_file():
        checks.append(Check("lock.exists", FAIL, f"missing {lock_path}"))
        return {
            "schema": "nanoca.pin-verification/v1",
            "repoRoot": str(repo),
            "ok": False,
            "checks": [check.to_dict() for check in checks],
            "environment": _environment(),
        }

    lock = load_lock(lock_path)
    checks.extend(_check_lock(lock))
    checks.extend(_check_toolchain(lock))
    checks.extend(_check_patches(repo, lock))
    checks.extend(_check_retained(repo, lock))
    checks.extend(_check_no_vendored_upstream(repo))
    checks.extend(_check_installed(repo, lock))

    py_ok = sys.version_info >= (3, 11)
    checks.append(
        Check(
            "python.version",
            PASS if py_ok else FAIL,
            f"python={platform.python_version()} requires>=3.11",
        )
    )
    ok = not any(check.status == FAIL for check in checks)
    return {
        "schema": "nanoca.pin-verification/v1",
        "repoRoot": str(repo),
        "ok": ok,
        "checks": [check.to_dict() for check in checks],
        "environment": _environment(),
    }


def _environment() -> dict[str, Any]:
    versions: dict[str, str] = {}
    for name in ("nanobot-ai", "nanoca", "nanoca-fixture", "pytest", "pytest-asyncio"):
        try:
            versions[name] = importlib_metadata.version(name)
        except importlib_metadata.PackageNotFoundError:
            versions[name] = "<not installed>"
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "packages": versions,
    }


def format_report(report: dict[str, Any]) -> str:
    """Render a compact human-readable verification summary."""
    lines = [f"NanoCA pin verification: {'PASS' if report.get('ok') else 'FAIL'}"]
    lines.append(f"repository: {report.get('repoRoot')}")
    env = report.get("environment") or {}
    lines.append(
        "environment: "
        f"{env.get('platform')} | python {env.get('python')} | packages {env.get('packages')}"
    )
    for check in report.get("checks", []):
        detail = str(check.get("detail", "")).replace("\n", " ")
        lines.append(f"[{check.get('status')}] {check.get('id')}: {detail}")
    return "\n".join(lines)
