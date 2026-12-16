"""Machine-readable upstream lock for NanoCA (``upstream/nanobot.lock``).

The lock is the single authority for:

* the pinned upstream repository, tag, commit and ``nanobot-ai`` version;
* the selected integration mode (public extension / local shim / minimal patch);
* the ordered minimal patch set and each patch's SHA-256;
* the unique local version used for the patched upstream wheel;
* the exact build/verification toolchain (Python, uv, Hatchling, the pinned
  build environment and the verification tools);
* the retained upstream license files and their hashes.

TOML is used because it is parsed by the Python 3.11+ standard library
(``tomllib``) and reviews well in diffs.
"""

from __future__ import annotations

import hashlib
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCHEMA = "nanoca.upstream-lock/v1"
LOCK_RELATIVE_PATH = Path("upstream") / "nanobot.lock"
_EXACT_VERSION_RE = re.compile(r"^\d+(?:\.\d+)+$")
_REQUIRED_BUILD_REQUIREMENTS = ("hatchling", "filelock", "loguru")


@dataclass(frozen=True)
class PatchRecord:
    """One ordered patch in the minimal upstream patch set."""

    file: str
    sha256: str
    description: str = ""


@dataclass(frozen=True)
class ToolchainLock:
    """Exact build/verification toolchain pinned in ``[toolchain]``."""

    python: str
    uv: str
    pytest: str
    pytest_asyncio: str
    lark_oapi: str
    build: dict[str, str]
    build_windows: dict[str, str]

    @property
    def build_requirements(self) -> dict[str, str]:
        """All exact packages installed into the wheel build environment."""
        return {**self.build, **self.build_windows}


@dataclass(frozen=True)
class UpstreamLock:
    """Parsed view of ``upstream/nanobot.lock``."""

    schema: str
    repository: str
    tag: str
    commit: str
    distribution: str
    version: str
    integration_mode: str
    entry_point_group: str
    patch_series: str
    patch_directory: str
    patch_order: tuple[str, ...]
    patches: tuple[PatchRecord, ...]
    local_version: str
    wheel_filename: str
    toolchain: ToolchainLock
    license_files: tuple[str, ...]
    license_sha256: dict[str, str]
    upstream_readme: str
    upstream_readme_sha256: str
    raw: dict[str, Any]

    @property
    def expected_distribution(self) -> str:
        """The exact ``nanobot-ai`` requirement NanoCA must depend on."""
        return f"{self.distribution}=={self.local_version}"

    def series_path(self, root: Path) -> Path:
        return root / self.patch_series

    def patch_path(self, root: Path, filename: str) -> Path:
        return root / self.patch_directory / filename


def repo_root() -> Path:
    """Return the NanoCA repository root when running from a checkout."""
    here = Path(__file__).resolve()
    for candidate in here.parents:
        if (candidate / LOCK_RELATIVE_PATH).is_file():
            return candidate
    return Path.cwd()


def default_lock_path(root: Path | None = None) -> Path:
    return (root or repo_root()) / LOCK_RELATIVE_PATH


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_series(path: Path) -> tuple[str, ...]:
    """Read a ``patches/nanobot/series`` file (blank lines and ``#`` ignored)."""
    if not path.is_file():
        raise FileNotFoundError(f"patch series not found: {path}")
    entries: list[str] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        entries.append(line)
    return tuple(entries)


def _table(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise ValueError(f"upstream lock is missing table [{key}]")
    return value


def _string(table: dict[str, Any], key: str, where: str) -> str:
    value = table.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"upstream lock is missing string [{where}].{key}")
    return value


def _string_list(table: dict[str, Any], key: str, where: str) -> tuple[str, ...]:
    value = table.get(key)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"upstream lock is missing string list [{where}].{key}")
    return tuple(value)


def _exact_version(table: dict[str, Any], key: str, where: str) -> str:
    value = _string(table, key, where)
    if not _EXACT_VERSION_RE.fullmatch(value):
        raise ValueError(f"upstream lock [{where}].{key} must be an exact version, got {value!r}")
    return value


def _version_map(table: dict[str, Any], where: str, *, nested: tuple[str, ...] = ()) -> dict[str, str]:
    versions: dict[str, str] = {}
    for key, value in table.items():
        if key in nested:
            continue
        if not isinstance(value, str) or not _EXACT_VERSION_RE.fullmatch(value):
            raise ValueError(f"upstream lock [{where}].{key} must be an exact version, got {value!r}")
        versions[key] = value
    return versions


def _load_toolchain(data: dict[str, Any]) -> ToolchainLock:
    toolchain = _table(data, "toolchain")
    build_table = _table(toolchain, "build")
    build = _version_map(build_table, "toolchain.build", nested=("windows",))
    for name in _REQUIRED_BUILD_REQUIREMENTS:
        if name not in build:
            raise ValueError(f"upstream lock is missing build requirement [{name}] in [toolchain.build]")
    raw_windows = build_table.get("windows")
    if raw_windows is None:
        build_windows: dict[str, str] = {}
    elif isinstance(raw_windows, dict):
        build_windows = _version_map(raw_windows, "toolchain.build.windows")
    else:
        raise ValueError("upstream lock [toolchain.build.windows] must be a table")
    return ToolchainLock(
        python=_exact_version(toolchain, "python", "toolchain"),
        uv=_exact_version(toolchain, "uv", "toolchain"),
        pytest=_exact_version(toolchain, "pytest", "toolchain"),
        pytest_asyncio=_exact_version(toolchain, "pytest-asyncio", "toolchain"),
        lark_oapi=_exact_version(toolchain, "lark-oapi", "toolchain"),
        build=build,
        build_windows=build_windows,
    )


def load_lock(path: Path | None = None) -> UpstreamLock:
    """Load and structurally validate the upstream lock."""
    lock_path = path or default_lock_path()
    data: dict[str, Any] = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    upstream = _table(data, "upstream")
    integration = _table(data, "integration")
    patches_table = _table(data, "patches")
    build = _table(data, "build")
    license_table = _table(data, "license")
    provenance = _table(data, "provenance")
    toolchain = _load_toolchain(data)

    raw_entries = patches_table.get("entries")
    if not isinstance(raw_entries, list):
        raise ValueError("upstream lock is missing [[patches.entries]]")
    patches: list[PatchRecord] = []
    for index, raw_entry in enumerate(raw_entries):
        if not isinstance(raw_entry, dict):
            raise ValueError(f"upstream lock [[patches.entries]] row {index} is not a table")
        patches.append(
            PatchRecord(
                file=_string(raw_entry, "file", f"patches.entries[{index}]"),
                sha256=_string(raw_entry, "sha256", f"patches.entries[{index}]"),
                description=str(raw_entry.get("description") or ""),
            )
        )

    raw_license_sha = license_table.get("sha256")
    if not isinstance(raw_license_sha, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in raw_license_sha.items()
    ):
        raise ValueError("upstream lock is missing string map [license.sha256]")

    return UpstreamLock(
        schema=_string(data, "schema", "root"),
        repository=_string(upstream, "repository", "upstream"),
        tag=_string(upstream, "tag", "upstream"),
        commit=_string(upstream, "commit", "upstream"),
        distribution=_string(upstream, "distribution", "upstream"),
        version=_string(upstream, "version", "upstream"),
        integration_mode=_string(integration, "mode", "integration"),
        entry_point_group=_string(integration, "entry_point_group", "integration"),
        patch_series=_string(integration, "patch_series", "integration"),
        patch_directory=_string(patches_table, "directory", "patches"),
        patch_order=_string_list(patches_table, "order", "patches"),
        patches=tuple(patches),
        local_version=_string(build, "local_version", "build"),
        wheel_filename=_string(build, "wheel", "build"),
        toolchain=toolchain,
        license_files=_string_list(license_table, "files", "license"),
        license_sha256=dict(raw_license_sha),
        upstream_readme=_string(provenance, "upstream_readme", "provenance"),
        upstream_readme_sha256=_string(provenance, "upstream_readme_sha256", "provenance"),
        raw=data,
    )
