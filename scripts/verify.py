#!/usr/bin/env python3
"""Cross-platform verification gate for NanoCA Stage A.

This script orchestrates the real, executed verification recorded in the PR:

0. scan tracked files for local absolute paths and lock/boundary integrity;
1. (optional) build the patched upstream wheel from the pinned commit via
   ``scripts/build-upstream-wheel.{ps1,sh}`` (the build script fetches the
   pinned source into a temp directory outside this repository and enforces
   the exact toolchain from ``[toolchain]`` in ``upstream/nanobot.lock``);
2. validate the build manifest toolchain, the wheel version and the patched
   modules it contains, and copy sanitized build evidence;
3. build the NanoCA product wheel and the independent Stage A fixture wheel with
   the locked build toolchain, then create a clean ``uv`` venv and install the
   patched upstream wheel, both project wheels and exact pinned dev tools;
4. verify wheel contents, hashes, the package manifest, imports, the Nanobot CLI,
   the engineering-only Stage A CLI and external fixture discovery;
5. run the NanoCA test suite;
6. run upstream regression tests (channels/manager surface) from a copy of the
   patched upstream tests against the installed patched wheel, in a venv that
   does NOT have NanoCA installed (so built-in discovery is not affected by the
   external fixture entry point), with the pinned lark-oapi version;
7. write a JSON summary plus raw logs under the evidence directory.

Evidence text is sanitized with stable placeholders (``$WORKSPACE``,
``$BUILD_ROOT``, ``$EVIDENCE_ROOT``, ``$HOME``, ``$TEMP``) before it is written
to logs/summary/JSON/copied build artifacts. Nothing here writes to
``site-packages`` directly or modifies the repository at validation time.
The evidence directory defaults outside the repository (so the installed
``nanobot`` import is not mistaken for a vendored copy); selected evidence is
copied into ``docs/verification/`` for the committed verification record.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from check_public_paths import sanitize_bytes, sanitize_text, scan_tracked_paths  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCK_PATH = REPO_ROOT / "upstream" / "nanobot.lock"
PLATFORM_TAG = "windows" if os.name == "nt" else "linux"
EXCLUDED_DIRS = {"__pycache__", ".pytest_cache", ".git", ".venv", "node_modules"}
_SANITIZE_ROOTS: dict[str, Any] = {}
_SANITIZE: Callable[[str], str] = lambda value: value

TOOLCHAIN_CODE = r"""
import importlib.metadata as metadata
import json
import platform
import sys

result = {"python": platform.python_version(), "packages": {}}
for name in sys.argv[1:]:
    try:
        result["packages"][name] = metadata.version(name)
    except metadata.PackageNotFoundError:
        result["packages"][name] = None
print("NANOCA_TOOLCHAIN_JSON=" + json.dumps(result, sort_keys=True))
"""

SMOKE_CODE = r"""
import dataclasses
import importlib.metadata as metadata
import inspect
import json
import sys

import nanobot
import nanoca
from nanobot.agent.runner import AgentRunner
from nanobot.agent.tools.registry import ToolRegistry
from nanobot.channels.base import BaseChannel
from nanobot.channels.context import ChannelRuntimeContext
from nanobot.channels.manager import ChannelManager
from nanobot.channels.plugin import ChannelPlugin
from nanobot.channels.registry import discover_plugins, load_channel_class

plugins = discover_plugins()
result = {
    "nanobot_version": getattr(nanobot, "__version__", None),
    "nanobot_file": getattr(nanobot, "__file__", None),
    "nanobot_ai_dist": metadata.version("nanobot-ai"),
    "nanoca_version": getattr(nanoca, "__version__", None),
    "nanoca_dist": metadata.version("nanoca"),
    "nanoca_fixture_dist": metadata.version("nanoca-fixture"),
    "agent_runner": f"{AgentRunner.__module__}.{AgentRunner.__qualname__}",
    "tool_registry": f"{ToolRegistry.__module__}.{ToolRegistry.__qualname__}",
    "channel_manager": f"{ChannelManager.__module__}.{ChannelManager.__qualname__}",
    "base_channel": f"{BaseChannel.__module__}.{BaseChannel.__qualname__}",
    "channel_plugin": f"{ChannelPlugin.__module__}.{ChannelPlugin.__qualname__}",
    "channel_runtime_context": f"{ChannelRuntimeContext.__module__}.{ChannelRuntimeContext.__qualname__}",
    "channel_plugin_factory_field": "factory" in {f.name for f in dataclasses.fields(ChannelPlugin)},
    "channel_plugin_load_factory_method": hasattr(ChannelPlugin, "load_channel_factory"),
    "channel_manager_runtime_services_param": "runtime_services" in inspect.signature(ChannelManager.__init__).parameters,
    "entry_point_group": "nanobot.channels",
    "entry_point_names": sorted(ep.name for ep in metadata.entry_points(group="nanobot.channels")),
    "channel_plugins": sorted(plugins),
    "fixture_plugin_present": "nanoca_fixture" in plugins,
    "builtin_plugins_present": sorted({"telegram", "discord", "slack", "email", "websocket"} & set(plugins)),
    "fixture_runtime_class": f"{load_channel_class('nanoca_fixture').__module__}.{load_channel_class('nanoca_fixture').__qualname__}",
    "python": sys.version.split()[0],
}
print("NANOCA_SMOKE_JSON=" + json.dumps(result, sort_keys=True))
"""


class GateFailure(RuntimeError):
    """Raised when a required verification step fails."""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def command_text(cmd: list[str]) -> str:
    if os.name == "nt":
        return subprocess.list2cmdline(cmd)
    return shlex.join(cmd)


def sanitize_value(value: Any) -> Any:
    """Recursively apply the evidence path sanitizer to a JSON-serializable value."""
    if isinstance(value, str):
        return _SANITIZE(value)
    if isinstance(value, list):
        return [sanitize_value(item) for item in value]
    if isinstance(value, dict):
        return {key: sanitize_value(item) for key, item in value.items()}
    return value


def sanitize_file(path: Path) -> None:
    if path.is_file():
        path.write_bytes(sanitize_bytes(path.read_bytes(), **_SANITIZE_ROOTS))


def parse_marker(output: str, prefix: str) -> dict[str, Any]:
    for line in output.splitlines():
        if line.startswith(prefix):
            try:
                return json.loads(line.split("=", 1)[1])
            except json.JSONDecodeError:
                return {}
    return {}


def load_toolchain(lock: dict[str, Any]) -> dict[str, Any]:
    exact = re.compile(r"^\d+(?:\.\d+)+$")

    def exact_version(table: dict[str, Any], key: str, where: str) -> str:
        value = table.get(key)
        if not isinstance(value, str) or not exact.fullmatch(value):
            raise GateFailure(f"upstream lock [{where}].{key} must be an exact version, got {value!r}")
        return value

    table = lock.get("toolchain")
    if not isinstance(table, dict):
        raise GateFailure("upstream lock is missing [toolchain]")
    build_table = table.get("build")
    if not isinstance(build_table, dict):
        raise GateFailure("upstream lock is missing [toolchain.build]")
    build: dict[str, str] = {}
    for key, value in build_table.items():
        if key == "windows":
            continue
        if not isinstance(value, str) or not exact.fullmatch(value):
            raise GateFailure(f"upstream lock [toolchain.build].{key} must be an exact version, got {value!r}")
        build[key] = value
    for required in ("hatchling", "filelock", "loguru"):
        if required not in build:
            raise GateFailure(f"upstream lock [toolchain.build] is missing {required}")
    windows_raw = build_table.get("windows", {})
    if not isinstance(windows_raw, dict):
        raise GateFailure("upstream lock [toolchain.build.windows] must be a table")
    build_windows: dict[str, str] = {}
    for key, value in windows_raw.items():
        if not isinstance(value, str) or not exact.fullmatch(value):
            raise GateFailure(
                f"upstream lock [toolchain.build.windows].{key} must be an exact version, got {value!r}"
            )
        build_windows[key] = value
    return {
        "python": exact_version(table, "python", "toolchain"),
        "uv": exact_version(table, "uv", "toolchain"),
        "pytest": exact_version(table, "pytest", "toolchain"),
        "pytest-asyncio": exact_version(table, "pytest-asyncio", "toolchain"),
        "lark-oapi": exact_version(table, "lark-oapi", "toolchain"),
        "build": build,
        "build_windows": build_windows,
    }


def verify_build_toolchain(manifest: dict[str, Any], toolchain: dict[str, Any]) -> dict[str, Any]:
    recorded = manifest.get("toolchain")
    if not isinstance(recorded, dict):
        raise GateFailure("build manifest is missing the toolchain section")
    python_row = recorded.get("python")
    if not isinstance(python_row, dict) or python_row.get("locked") != toolchain["python"] or python_row.get("actual") != toolchain["python"]:
        raise GateFailure(
            f"build manifest Python {python_row!r} does not match lock [toolchain].python={toolchain['python']}"
        )
    uv_row = recorded.get("uv")
    if not isinstance(uv_row, dict) or uv_row.get("locked") != toolchain["uv"] or uv_row.get("actual") != toolchain["uv"]:
        raise GateFailure(
            f"build manifest uv {uv_row!r} does not match lock [toolchain].uv={toolchain['uv']}"
        )
    expected = dict(toolchain["build"])
    if os.name == "nt":
        expected.update(toolchain["build_windows"])
    requirements = recorded.get("requirements")
    if not isinstance(requirements, dict):
        raise GateFailure("build manifest toolchain requirements are missing")
    if set(requirements) != set(expected):
        raise GateFailure(
            f"build manifest build requirements {sorted(requirements)} != locked {sorted(expected)}"
        )
    for name, version in expected.items():
        row = requirements.get(name)
        if not isinstance(row, dict) or row.get("locked") != version or row.get("actual") != version:
            raise GateFailure(
                f"build manifest requirement {name}={row!r} does not match lock {version!r}"
            )
    return {"status": "PASS", "python": python_row, "uv": uv_row, "requirements": requirements}


def load_lock(path: Path) -> dict[str, Any]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != "nanoca.upstream-lock/v1":
        raise GateFailure(f"unexpected lock schema in {path}")
    return data


def tool_output(cmd: list[str]) -> str:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"<unavailable: {exc}>"
    return (proc.stdout or proc.stderr or "").strip()


def tool_version(cmd: list[str]) -> str:
    output = tool_output(cmd)
    return output.splitlines()[0] if output else ""


def run_command(
    name: str,
    cmd: list[str],
    *,
    logs_dir: Path,
    cwd: Path,
    env: dict[str, str] | None = None,
    timeout: int | None = None,
    required: bool = True,
) -> dict[str, Any]:
    """Run one command, save a raw log, and return a structured step record."""
    log_path = logs_dir / f"{name}.log"
    resolved_env = os.environ.copy() if env is None else dict(env)
    started = time.time()
    header = (
        f"# step: {name}\n"
        f"# started: {utc_now()}\n"
        f"# cwd: {_SANITIZE(str(cwd))}\n"
        f"# command: {_SANITIZE(command_text(cmd))}\n"
    )
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=resolved_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(_SANITIZE(header + f"\n# command not found: {exc}\n"), encoding="utf-8")
        raise GateFailure(f"{name}: command not found: {cmd[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(
            _SANITIZE(
                header + f"\n# TIMEOUT after {timeout}s\n{(exc.stdout or '')}\n{(exc.stderr or '')}\n"
            ),
            encoding="utf-8",
        )
        raise GateFailure(f"{name}: timed out after {timeout}s") from exc
    output = proc.stdout or ""
    if proc.stderr:
        output += "\n[stderr]\n" + proc.stderr
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        _SANITIZE(header + f"# finished: {utc_now()}\n# exit code: {proc.returncode}\n\n{output}\n"),
        encoding="utf-8",
    )
    step = {
        "name": name,
        "command": _SANITIZE(command_text(cmd)),
        "cwd": _SANITIZE(str(cwd)),
        "exitCode": proc.returncode,
        "status": "PASS" if proc.returncode == 0 else "FAIL",
        "durationSeconds": round(time.time() - started, 2),
        "log": _SANITIZE(str(log_path)),
        "output": output,
    }
    if required and proc.returncode != 0:
        raise GateFailure(f"{name} exited with code {proc.returncode} (see {log_path})")
    return step


def test_environment(evidence_dir: Path) -> dict[str, str]:
    """Redirect HOME/USERPROFILE/TMP so CLI/tests never touch ~/.nanobot."""
    env = os.environ.copy()
    home = evidence_dir / "home"
    tmp = evidence_dir / "tmp"
    cache = evidence_dir / "uv-cache"
    home.mkdir(parents=True, exist_ok=True)
    tmp.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    env["TMP"] = str(tmp)
    env["TEMP"] = str(tmp)
    if os.name != "nt":
        env["TMPDIR"] = str(tmp)
    # The sandbox may deny locks in the user's default uv cache; keep uv
    # invocations (e.g. optional-feature fallback inside upstream tests) in the
    # evidence scratch instead. UV_PYTHON_INSTALL_DIR is intentionally kept so
    # uv still finds its managed interpreters.
    env["UV_CACHE_DIR"] = str(cache)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("PYTHONPATH", None)
    return env


def clean_environment() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def find_wheel(build_root: Path, lock: dict[str, Any], explicit: Path | None) -> Path:
    if explicit is not None:
        if not explicit.is_file():
            raise GateFailure(f"--wheel not found: {explicit}")
        return explicit
    expected = build_root / "dist" / lock["build"]["wheel"]
    candidates = [expected, REPO_ROOT / "dist" / lock["build"]["wheel"]]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    found = sorted(
        build_root.rglob("nanobot_ai-*.whl"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    if found:
        return found[0]
    raise GateFailure(
        f"patched wheel not found (expected {expected}); run scripts/build-upstream-wheel.* first"
    )


def inspect_wheel(wheel: Path, lock: dict[str, Any]) -> dict[str, Any]:
    local_version = lock["build"]["local_version"]
    distribution = lock["upstream"]["distribution"]
    names: list[str] = []
    metadata_text = ""
    entry_points_text = ""
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        for name in names:
            if name.endswith(".dist-info/METADATA") and name.startswith(distribution.replace("-", "_") + "-"):
                metadata_text = archive.read(name).decode("utf-8", errors="replace")
            if name.endswith(".dist-info/entry_points.txt") and name.startswith(distribution.replace("-", "_") + "-"):
                entry_points_text = archive.read(name).decode("utf-8", errors="replace")
    metadata_version = None
    metadata_name = None
    for line in metadata_text.splitlines():
        if line.startswith("Version:"):
            metadata_version = line.split(":", 1)[1].strip()
        elif line.startswith("Name:"):
            metadata_name = line.split(":", 1)[1].strip()
    checks = {
        "filenameMatchesLock": wheel.name == lock["build"]["wheel"],
        "metadataName": metadata_name,
        "metadataVersion": metadata_version,
        "versionMatchesLocalVersion": metadata_version == local_version,
        "containsPatchedRegistry": "nanobot/channels/registry.py" in names,
        "containsPatchedContext": "nanobot/channels/context.py" in names,
        "containsLicense": any(name.endswith("licenses/LICENSE") for name in names),
        "containsThirdPartyNotices": any(name.endswith("licenses/THIRD_PARTY_NOTICES.md") for name in names),
    }
    if not checks["filenameMatchesLock"]:
        raise GateFailure(
            f"wheel filename {wheel.name!r} != lock wheel {lock['build']['wheel']!r}"
        )
    if not checks["versionMatchesLocalVersion"]:
        raise GateFailure(
            f"wheel metadata Version={metadata_version!r} != lock local_version {local_version!r}"
        )
    if not checks["containsPatchedRegistry"] or not checks["containsPatchedContext"]:
        raise GateFailure("wheel does not contain the patched upstream channel modules")
    checks["sha256"] = sha256_file(wheel)
    checks["sizeBytes"] = wheel.stat().st_size
    return checks


def build_project_wheel(
    name: str,
    project_dir: Path,
    output_dir: Path,
    *,
    uv_bin: str,
    toolchain_python: Path,
    logs_dir: Path,
    env: dict[str, str],
    timeout: int,
) -> tuple[Path, dict[str, Any]]:
    """Build one local project wheel with the already-locked Hatchling environment."""
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    step = run_command(
        f"00-build-{name}-wheel",
        [
            uv_bin,
            "build",
            "--wheel",
            "--no-build-isolation",
            "--python",
            str(toolchain_python),
            "--out-dir",
            str(output_dir),
            str(project_dir),
        ],
        logs_dir=logs_dir,
        cwd=REPO_ROOT,
        env=env,
        timeout=timeout,
    )
    wheels = sorted(output_dir.glob("*.whl"))
    if len(wheels) != 1:
        raise GateFailure(
            f"{name} wheel build produced {len(wheels)} wheels in {output_dir}: "
            f"{[wheel.name for wheel in wheels]}"
        )
    step["output"] = ""
    return wheels[0], step


def inspect_project_wheel(
    wheel: Path,
    *,
    expected_name: str,
    expected_version: str,
    expected_modules: list[str],
    expected_requirement: str,
    expected_entry_points: str | None = None,
) -> dict[str, Any]:
    """Verify a NanoCA/fixture wheel's exact importable files and metadata."""
    with zipfile.ZipFile(wheel) as archive:
        names = sorted(name for name in archive.namelist() if not name.endswith("/"))
        metadata_path = next(
            (name for name in names if name.endswith(".dist-info/METADATA")),
            None,
        )
        entry_points_path = next(
            (name for name in names if name.endswith(".dist-info/entry_points.txt")),
            None,
        )
        if metadata_path is None:
            raise GateFailure(f"{wheel.name} has no dist-info/METADATA")
        metadata_text = archive.read(metadata_path).decode("utf-8", errors="replace")
        entry_points_text = (
            archive.read(entry_points_path).decode("utf-8", errors="replace").strip()
            if entry_points_path else ""
        )
    metadata_name = next(
        (line.split(":", 1)[1].strip() for line in metadata_text.splitlines() if line.startswith("Name:")),
        None,
    )
    metadata_version = next(
        (line.split(":", 1)[1].strip() for line in metadata_text.splitlines() if line.startswith("Version:")),
        None,
    )
    requirements = [
        line.split(":", 1)[1].strip()
        for line in metadata_text.splitlines()
        if line.startswith("Requires-Dist:")
    ]
    modules = sorted(
        name for name in names
        if ".dist-info/" not in name and not name.endswith(".pyc")
    )
    expected_modules = sorted(expected_modules)
    if metadata_name != expected_name:
        raise GateFailure(f"{wheel.name} metadata Name={metadata_name!r}, expected {expected_name!r}")
    if metadata_version != expected_version:
        raise GateFailure(
            f"{wheel.name} metadata Version={metadata_version!r}, expected {expected_version!r}"
        )
    if modules != expected_modules:
        raise GateFailure(
            f"{wheel.name} module contents differ from the package boundary: "
            f"actual={modules} expected={expected_modules}"
        )
    if expected_requirement not in requirements:
        raise GateFailure(
            f"{wheel.name} does not require the locked upstream distribution {expected_requirement!r}: "
            f"{requirements}"
        )
    if expected_entry_points is None and entry_points_text:
        raise GateFailure(f"{wheel.name} unexpectedly publishes entry points: {entry_points_text!r}")
    if expected_entry_points is not None and entry_points_text != expected_entry_points:
        raise GateFailure(
            f"{wheel.name} entry points differ: actual={entry_points_text!r} "
            f"expected={expected_entry_points!r}"
        )
    return {
        "filename": wheel.name,
        "files": names,
        "metadataName": metadata_name,
        "metadataVersion": metadata_version,
        "requiresDist": requirements,
        "modules": modules,
        "entryPoints": entry_points_text or None,
        "sha256": sha256_file(wheel),
        "sizeBytes": wheel.stat().st_size,
    }


def patch_hashes(lock: dict[str, Any], repo_root: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for entry in lock["patches"]["entries"]:
        path = repo_root / lock["patches"]["directory"] / entry["file"]
        if not path.is_file():
            raise GateFailure(f"missing patch file: {path}")
        actual = sha256_file(path)
        rows.append(
            {
                "file": entry["file"],
                "sha256": actual,
                "lockSha256": entry["sha256"],
                "status": "PASS" if actual == entry["sha256"] else "FAIL",
            }
        )
    return rows


def parse_pytest(output: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for label in (
        "passed",
        "failed",
        "skipped",
        "errors",
        "error",
        "warnings",
        "warning",
        "xfailed",
        "xpassed",
        "deselected",
    ):
        match = re.search(rf"(\d+) {label}\b", output)
        if match:
            counts[label] = int(match.group(1))
    return counts


def find_patched_source(build_root: Path, manifest: dict[str, Any] | None) -> Path | None:
    """Locate the patched upstream source tree produced by the build script."""
    candidates: list[str] = []

    def collect(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                lowered = key.lower()
                if isinstance(item, str) and any(
                    marker in lowered for marker in ("source", "work", "path", "dir")
                ):
                    candidates.append(item)
                elif isinstance(item, (dict, list)):
                    collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    if manifest:
        collect(manifest)
    for candidate in candidates:
        path = Path(candidate)
        if not path.is_absolute():
            path = (build_root / path).resolve()
        if path.is_dir() and (path / "nanobot" / "channels" / "context.py").is_file():
            return path
    # Structural fallback: the patched work tree contains context.py (patch-only).
    matches: list[Path] = []
    for found in build_root.rglob("nanobot/channels/context.py"):
        root = found.parents[2]
        if (root / "tests" / "channels").is_dir():
            matches.append(root)
    if not matches:
        return None
    matches.sort(key=lambda item: item.stat().st_mtime, reverse=True)
    return matches[0]


def copy_upstream_tests(source_dir: Path, destination: Path) -> list[str]:
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True, exist_ok=True)
    ignore = shutil.ignore_patterns(*EXCLUDED_DIRS)
    for relative in ("tests", "scripts"):
        src = source_dir / relative
        if src.is_dir():
            shutil.copytree(src, destination / relative, ignore=ignore)
    for name in ("conftest.py", "pyproject.toml"):
        src = source_dir / name
        if src.is_file():
            shutil.copy2(src, destination / name)
    selectors: list[str] = []
    channels_dir = destination / "tests" / "channels"
    preferred = [
        "test_channel_plugins.py",
        "test_base_channel.py",
        "test_channel_contracts.py",
    ]
    for name in preferred:
        if (channels_dir / name).is_file():
            selectors.append(f"tests/channels/{name}")
    for pattern in ("test_channel_manager_*.py", "*entry_point*.py", "*channel_factory*.py"):
        for path in sorted(channels_dir.glob(pattern)):
            selector = f"tests/channels/{path.name}"
            if selector not in selectors:
                selectors.append(selector)
    return selectors


def main(argv: list[str] | None = None) -> int:
    global _SANITIZE, _SANITIZE_ROOTS

    parser = argparse.ArgumentParser(description="Run the NanoCA Stage A verification gate")
    parser.add_argument("--wheel", type=Path, default=None, help="use an existing patched wheel instead of building")
    parser.add_argument("--skip-build", action="store_true", help="do not invoke the upstream wheel build")
    parser.add_argument(
        "--build-root",
        type=Path,
        default=None,
        help="build root outside the repo (default $NANOCA_BUILD_ROOT or $TEMP/nanoca-build)",
    )
    parser.add_argument(
        "--evidence-dir",
        type=Path,
        default=None,
        help="evidence directory outside the repo (default $NANOCA_EVIDENCE_DIR or $TEMP/nanoca-evidence/<platform>)",
    )
    parser.add_argument("--skip-upstream-regression", action="store_true", help="skip the upstream channel regression tests")
    parser.add_argument("--timeout", type=int, default=1800, help="per-command timeout in seconds")
    args = parser.parse_args(argv)

    evidence_dir = (
        args.evidence_dir
        if args.evidence_dir is not None
        else Path(
            os.environ.get("NANOCA_EVIDENCE_DIR")
            or (Path(tempfile.gettempdir()) / "nanoca-evidence" / PLATFORM_TAG)
        )
    ).resolve()
    logs_dir = evidence_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    build_root = (
        args.build_root
        if args.build_root is not None
        else Path(os.environ.get("NANOCA_BUILD_ROOT") or (Path(tempfile.gettempdir()) / "nanoca-build"))
    ).resolve()
    evidence_dir.mkdir(parents=True, exist_ok=True)

    _SANITIZE_ROOTS = {
        "workspace": REPO_ROOT,
        "build_root": build_root,
        "evidence_root": evidence_dir,
        "home": Path.home(),
        "temp": Path(tempfile.gettempdir()),
    }
    _SANITIZE = lambda text: sanitize_text(text, **_SANITIZE_ROOTS)  # noqa: E731

    lock = load_lock(LOCK_PATH)
    toolchain = load_toolchain(lock)
    locked_python = toolchain["python"]
    local_version = lock["build"]["local_version"]
    distribution = lock["upstream"]["distribution"]
    started = utc_now()

    summary: dict[str, Any] = {
        "schema": "nanoca.verification-summary/v1",
        "startedAt": started,
        "platform": PLATFORM_TAG,
        "repository": str(REPO_ROOT),
        "buildRoot": str(build_root),
        "evidenceDir": str(evidence_dir),
        "lock": {
            "commit": lock["upstream"]["commit"],
            "tag": lock["upstream"]["tag"],
            "version": lock["upstream"]["version"],
            "localVersion": local_version,
            "wheel": lock["build"]["wheel"],
        },
        "toolchain": {
            "locked": {
                "python": toolchain["python"],
                "uv": toolchain["uv"],
                "build": toolchain["build"],
                "build_windows": toolchain["build_windows"],
                "pytest": toolchain["pytest"],
                "pytest-asyncio": toolchain["pytest-asyncio"],
                "lark-oapi": toolchain["lark-oapi"],
            },
            "driver": {
                "python": platform.python_version(),
                "implementation": platform.python_implementation(),
            },
        },
        "environment": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "implementation": platform.python_implementation(),
        },
        "steps": [],
        "checks": {},
    }
    try:
        uv_bin = shutil.which("uv")
        if not uv_bin:
            raise GateFailure("uv is required for the build/clean-environment steps")
        uv_version_string = tool_version([uv_bin, "--version"])
        uv_match = re.match(r"^uv\s+(\S+)", uv_version_string)
        uv_version = uv_match.group(1) if uv_match else ""
        if uv_version != toolchain["uv"]:
            raise GateFailure(
                f"uv version mismatch: lock={toolchain['uv']} actual={uv_version or '<unknown>'} "
                f"({uv_version_string or '<no output>'}); install uv {toolchain['uv']}"
            )
        summary["environment"]["uv"] = uv_version_string
        summary["toolchain"]["driver"]["uv"] = uv_version_string
        summary["environment"]["git"] = tool_version(["git", "--version"])
        summary["git"] = {
            "head": tool_version(["git", "rev-parse", "HEAD"]),
            "branch": tool_version(["git", "rev-parse", "--abbrev-ref", "HEAD"]),
            "status": tool_output(["git", "status", "--porcelain"]),
        }

        # 0a. public-repository hygiene: tracked files must not contain local absolute paths
        public_scan = scan_tracked_paths(REPO_ROOT)
        public_scan_log = logs_dir / "public-path-scan.log"
        public_scan_log.write_text(
            _SANITIZE(json.dumps(public_scan, indent=2, sort_keys=True) + "\n"), encoding="utf-8"
        )
        summary["checks"]["publicPaths"] = {
            "ok": public_scan["ok"],
            "filesScanned": public_scan["filesScanned"],
            "patterns": public_scan["patterns"],
            "findings": public_scan["findings"][:20],
        }
        summary["steps"].append(
            {
                "name": "public-path-scan",
                "command": "check_public_paths.scan_tracked_paths(REPO_ROOT)",
                "cwd": _SANITIZE(str(REPO_ROOT)),
                "exitCode": 0 if public_scan["ok"] else 1,
                "status": "PASS" if public_scan["ok"] else "FAIL",
                "log": _SANITIZE(str(public_scan_log)),
            }
        )
        if not public_scan["ok"]:
            bad_files = sorted({finding["file"] for finding in public_scan["findings"]})
            raise GateFailure(f"public-path scan found local absolute paths in tracked files: {bad_files}")

        # 0b. lock/patch integrity
        patches = patch_hashes(lock, REPO_ROOT)
        summary["checks"]["patches"] = patches
        bad_patches = [row["file"] for row in patches if row["status"] != "PASS"]
        if bad_patches:
            raise GateFailure(f"patch SHA-256 mismatch or placeholder in lock: {bad_patches}")

        # 1. build (or use explicit wheel)
        wheel: Path
        build_ran = False
        existing_build_logs: set[str] = set()
        if args.wheel is not None:
            wheel = args.wheel.resolve()
            summary["steps"].append({"name": "build", "status": "SKIPPED", "reason": "--wheel provided"})
        elif args.skip_build:
            summary["steps"].append({"name": "build", "status": "SKIPPED", "reason": "--skip-build"})
            wheel = find_wheel(build_root, lock, None)
        else:
            build_ran = True
            build_root.mkdir(parents=True, exist_ok=True)
            build_logs_root = build_root / "logs"
            existing_build_logs = (
                {path.name for path in build_logs_root.glob("*") if path.is_file()}
                if build_logs_root.is_dir()
                else set()
            )
            env = clean_environment()
            env["NANOCA_BUILD_ROOT"] = str(build_root)
            env["NANOCA_LOCK"] = str(LOCK_PATH)
            # uv cache must be writable in this sandbox; keep it in evidence.
            uv_cache = evidence_dir / "uv-cache"
            uv_cache.mkdir(parents=True, exist_ok=True)
            env["UV_CACHE_DIR"] = str(uv_cache)
            if os.name == "nt":
                shell = shutil.which("powershell") or shutil.which("pwsh")
                if not shell:
                    raise GateFailure("PowerShell is required to run scripts/build-upstream-wheel.ps1")
                cmd = [
                    shell,
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(REPO_ROOT / "scripts" / "build-upstream-wheel.ps1"),
                    "-BuildRoot",
                    str(build_root),
                    "-LockPath",
                    str(LOCK_PATH),
                ]
            else:
                cmd = [
                    "sh",
                    str(REPO_ROOT / "scripts" / "build-upstream-wheel.sh"),
                    "--build-root",
                    str(build_root),
                    "--lock",
                    str(LOCK_PATH),
                ]
            step = run_command("00-build-upstream-wheel", cmd, logs_dir=logs_dir, cwd=REPO_ROOT, env=env, timeout=args.timeout)
            step["output"] = ""  # keep summary small; raw log is on disk
            summary["steps"].append(step)
            wheel = find_wheel(build_root, lock, None)

        summary["wheel"] = {"path": str(wheel), "sha256": sha256_file(wheel), "sizeBytes": wheel.stat().st_size}
        summary["checks"]["wheel"] = inspect_wheel(wheel, lock)

        # Build the two local distributions with the same exact toolchain used
        # for the upstream wheel. The fixture is a separate test-only package;
        # it is never included in the NanoCA product wheel.
        toolchain_venv = build_root / "toolchain-venv"
        toolchain_python = toolchain_venv / ("Scripts" if os.name == "nt" else "bin") / (
            "python.exe" if os.name == "nt" else "python"
        )
        if not toolchain_python.is_file():
            raise GateFailure(
                f"locked build toolchain venv not found: {toolchain_python}; "
                "run the upstream wheel build before package verification"
            )
        package_build_env = clean_environment()
        package_build_env["UV_CACHE_DIR"] = str(evidence_dir / "uv-cache")
        nanoca_wheel, nanoca_build_step = build_project_wheel(
            "nanoca",
            REPO_ROOT,
            build_root / "package-wheels" / "nanoca",
            uv_bin=uv_bin,
            toolchain_python=toolchain_python,
            logs_dir=logs_dir,
            env=package_build_env,
            timeout=args.timeout,
        )
        summary["steps"].append(nanoca_build_step)
        fixture_project = REPO_ROOT / "tests" / "fixtures" / "nanoca-fixture"
        fixture_wheel, fixture_build_step = build_project_wheel(
            "nanoca-fixture",
            fixture_project,
            build_root / "package-wheels" / "nanoca-fixture",
            uv_bin=uv_bin,
            toolchain_python=toolchain_python,
            logs_dir=logs_dir,
            env=package_build_env,
            timeout=args.timeout,
        )
        summary["steps"].append(fixture_build_step)
        package_manifest = {
            "schema": "nanoca.package-build-manifest/v1",
            "lock": {
                "path": "upstream/nanobot.lock",
                "sha256": sha256_file(LOCK_PATH),
                "upstreamLocalVersion": local_version,
                "upstreamWheel": {
                    "filename": wheel.name,
                    "sha256": sha256_file(wheel),
                },
                "patches": patch_hashes(lock, REPO_ROOT),
            },
            "packages": {
                "nanoca": inspect_project_wheel(
                    nanoca_wheel,
                    expected_name="nanoca",
                    expected_version="0.1.0",
                    expected_modules=["nanoca/__init__.py", "nanoca/version.py"],
                    expected_requirement=f"nanobot-ai=={local_version}",
                ),
                "nanoca-fixture": inspect_project_wheel(
                    fixture_wheel,
                    expected_name="nanoca-fixture",
                    expected_version="0.1.0",
                    expected_modules=[
                        "nanoca_fixture/__init__.py",
                        "nanoca_fixture/config.py",
                        "nanoca_fixture/executor.py",
                        "nanoca_fixture/factory.py",
                        "nanoca_fixture/plugin.py",
                        "nanoca_fixture/runtime.py",
                    ],
                    expected_requirement=f"nanobot-ai=={local_version}",
                    expected_entry_points=(
                        "[nanobot.channels]\nnanoca_fixture = nanoca_fixture.plugin:PLUGIN"
                    ),
                ),
            },
        }
        package_manifest_path = build_root / "manifest" / "package-build-manifest.json"
        package_manifest_path.parent.mkdir(parents=True, exist_ok=True)
        package_manifest_path.write_text(
            json.dumps(package_manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        package_manifest_evidence = evidence_dir / "package-build-manifest.json"
        package_manifest_evidence.write_text(
            _SANITIZE(json.dumps(package_manifest, indent=2, sort_keys=True) + "\n"),
            encoding="utf-8",
        )
        summary["checks"]["packageWheels"] = package_manifest["packages"]
        summary["packageManifest"] = _SANITIZE(str(package_manifest_evidence))

        # 2. verify the build manifest toolchain, copy sanitized build evidence,
        #    locate the patched source tree for the upstream regression tests
        manifest_path = build_root / "manifest" / "build-manifest.json"
        manifest: dict[str, Any] | None = None
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                manifest = None
        if build_ran:
            if manifest is None:
                raise GateFailure(f"build manifest not found or unreadable: {manifest_path}")
            summary["checks"]["buildToolchain"] = verify_build_toolchain(manifest, toolchain)
            summary["toolchain"]["build"] = manifest.get("toolchain")
            evidence_manifest = evidence_dir / "build-manifest.json"
            evidence_manifest.write_text(
                _SANITIZE(json.dumps(manifest, indent=2, sort_keys=True) + "\n"), encoding="utf-8"
            )
            summary["buildManifest"] = _SANITIZE(str(evidence_manifest))
            build_logs_dir = evidence_dir / "build-logs"
            build_logs_dir.mkdir(parents=True, exist_ok=True)
            for source in sorted((build_root / "logs").glob("*")):
                if not source.is_file() or source.name in existing_build_logs:
                    continue
                (build_logs_dir / source.name).write_bytes(
                    sanitize_bytes(source.read_bytes(), **_SANITIZE_ROOTS)
                )
        else:
            summary["buildManifest"] = _SANITIZE(str(manifest_path)) if manifest_path.is_file() else None
            if manifest is not None:
                summary["toolchain"]["build"] = manifest.get("toolchain")

        # 3. clean venv + install
        venv_dir = evidence_dir / "venv"
        env_clean = clean_environment()
        env_clean["UV_CACHE_DIR"] = str(evidence_dir / "uv-cache")
        (evidence_dir / "uv-cache").mkdir(parents=True, exist_ok=True)
        step = run_command(
            "01-create-venv",
            [uv_bin, "venv", "--python", locked_python, "--seed", "--clear", str(venv_dir)],
            logs_dir=logs_dir,
            cwd=REPO_ROOT,
            env=env_clean,
            timeout=args.timeout,
        )
        step["output"] = ""
        summary["steps"].append(step)
        venv_bin = venv_dir / ("Scripts" if os.name == "nt" else "bin")
        vpy = venv_bin / ("python.exe" if os.name == "nt" else "python")
        if not vpy.is_file():
            raise GateFailure(f"venv python not found: {vpy}")

        def uv_pip(name: str, extra: list[str]) -> dict[str, Any]:
            step = run_command(
                name,
                [uv_bin, "pip", "install", "--python", str(vpy), *extra],
                logs_dir=logs_dir,
                cwd=REPO_ROOT,
                env=env_clean,
                timeout=args.timeout,
            )
            step["output"] = ""
            summary["steps"].append(step)
            return step

        uv_pip("02-install-patched-wheel", [str(wheel)])
        uv_pip(
            "03-install-dev-tools",
            [f"pytest=={toolchain['pytest']}", f"pytest-asyncio=={toolchain['pytest-asyncio']}"],
        )
        # Install the actual NanoCA wheel and the independent test-only fixture wheel.
        uv_pip("04-install-nanoca-wheel", [str(nanoca_wheel)])
        uv_pip("04b-install-nanoca-fixture-wheel", [str(fixture_wheel)])
        check_step = run_command(
            "05-uv-pip-check",
            [uv_bin, "pip", "check", "--python", str(vpy)],
            logs_dir=logs_dir,
            cwd=REPO_ROOT,
            env=env_clean,
            timeout=args.timeout,
        )
        check_step["output"] = ""
        summary["steps"].append(check_step)

        env_test = test_environment(evidence_dir)

        # 3b. verify the actual installed toolchain in the clean venv
        toolchain_step = run_command(
            "05b-verify-installed-toolchain",
            [
                str(vpy),
                "-c",
                TOOLCHAIN_CODE,
                "nanobot-ai",
                "nanoca",
                "nanoca-fixture",
                "pytest",
                "pytest-asyncio",
            ],
            logs_dir=logs_dir,
            cwd=REPO_ROOT,
            env=env_test,
            timeout=args.timeout,
        )
        installed_payload = parse_marker(toolchain_step["output"], "NANOCA_TOOLCHAIN_JSON=")
        toolchain_step["output"] = ""
        summary["steps"].append(toolchain_step)
        if not installed_payload:
            raise GateFailure("installed-toolchain check did not emit NANOCA_TOOLCHAIN_JSON")
        installed_packages = installed_payload.get("packages", {})
        for label, actual, expected in (
            ("python", installed_payload.get("python"), locked_python),
            ("nanobot-ai", installed_packages.get("nanobot-ai"), local_version),
            ("nanoca", installed_packages.get("nanoca"), "0.1.0"),
            ("nanoca-fixture", installed_packages.get("nanoca-fixture"), "0.1.0"),
            ("pytest", installed_packages.get("pytest"), toolchain["pytest"]),
            ("pytest-asyncio", installed_packages.get("pytest-asyncio"), toolchain["pytest-asyncio"]),
        ):
            if actual != expected:
                raise GateFailure(
                    f"installed {label} version mismatch: actual={actual!r} expected={expected!r}"
                )
        summary["checks"]["installedToolchain"] = installed_payload
        summary["toolchain"]["installed"] = installed_payload

        # 4. smoke imports / discovery
        smoke = run_command(
            "06-smoke-imports",
            [str(vpy), "-c", SMOKE_CODE],
            logs_dir=logs_dir,
            cwd=evidence_dir,
            env=env_test,
            timeout=args.timeout,
        )
        smoke_payload: dict[str, Any] = {}
        for line in smoke["output"].splitlines():
            if line.startswith("NANOCA_SMOKE_JSON="):
                smoke_payload = json.loads(line.split("=", 1)[1])
        smoke["output"] = ""
        summary["steps"].append(smoke)
        summary["checks"]["smoke"] = smoke_payload
        if not smoke_payload:
            raise GateFailure("smoke import check did not emit NANOCA_SMOKE_JSON")
        if smoke_payload.get("nanobot_ai_dist") != local_version:
            raise GateFailure(
                f"installed {distribution} version {smoke_payload.get('nanobot_ai_dist')!r} != {local_version!r}"
            )
        if smoke_payload.get("nanoca_dist") != "0.1.0":
            raise GateFailure(
                f"NanoCA product distribution version mismatch: {smoke_payload.get('nanoca_dist')!r}"
            )
        if smoke_payload.get("nanoca_fixture_dist") != "0.1.0":
            raise GateFailure(
                f"nanoca-fixture distribution version mismatch: {smoke_payload.get('nanoca_fixture_dist')!r}"
            )
        nanoca_module_path = Path(str(smoke_payload.get("nanoca_file") or "")).resolve()
        if REPO_ROOT.resolve() in nanoca_module_path.parents:
            raise GateFailure(
                f"NanoCA import resolved inside the source checkout instead of the installed wheel: {nanoca_module_path}"
            )
        if not smoke_payload.get("fixture_plugin_present"):
            raise GateFailure("nanoca_fixture was not discovered by nanobot.channels.registry.discover_plugins()")
        if not smoke_payload.get("channel_plugin_factory_field") or not smoke_payload.get("channel_manager_runtime_services_param"):
            raise GateFailure("patched channel factory/runtime_services contract is missing")

        # 5. CLI smoke
        nanobot_bin = venv_bin / ("nanobot.exe" if os.name == "nt" else "nanobot")
        stage_a_cli = REPO_ROOT / "tools" / "stage-a" / "nanoca_stage_a" / "cli.py"
        cli_steps = [
            ("07-nanobot-version", [str(nanobot_bin), "--version"]),
            ("08-nanobot-help", [str(nanobot_bin), "--help"]),
            ("09-nanobot-plugins-list", [str(nanobot_bin), "plugins", "list"]),
            ("10-stage-a-tool-version", [str(vpy), str(stage_a_cli), "version"]),
        ]
        for name, cmd in cli_steps:
            step = run_command(name, cmd, logs_dir=logs_dir, cwd=evidence_dir, env=env_test, timeout=args.timeout)
            step["output"] = ""
            summary["steps"].append(step)

        verify_pin_json = evidence_dir / "verify-pin.json"
        step = run_command(
            "11-nanoca-verify-pin",
            [str(vpy), str(stage_a_cli), "verify-pin", "--repo-root", str(REPO_ROOT), "--json", str(verify_pin_json)],
            logs_dir=logs_dir,
            cwd=evidence_dir,
            env=env_test,
            timeout=args.timeout,
        )
        step["output"] = ""
        summary["steps"].append(step)
        sanitize_file(verify_pin_json)

        probe_json = evidence_dir / "probe-final.json"
        step = run_command(
            "12-nanoca-probe",
            [str(vpy), str(stage_a_cli), "probe", "--json", str(probe_json)],
            logs_dir=logs_dir,
            cwd=evidence_dir,
            env=env_test,
            timeout=args.timeout,
        )
        step["output"] = ""
        summary["steps"].append(step)
        sanitize_file(probe_json)

        # 6. NanoCA test suite
        tests = run_command(
            "13-nanoca-pytest",
            [
                str(vpy),
                "-m",
                "pytest",
                "tests",
                "-q",
                "-rs",
                "-p",
                "no:cacheprovider",
                "-o",
                "asyncio_default_fixture_loop_scope=function",
            ],
            logs_dir=logs_dir,
            cwd=REPO_ROOT,
            env=env_test,
            timeout=args.timeout,
        )
        summary["checks"]["nanocaTests"] = parse_pytest(tests["output"])
        tests["output"] = ""
        summary["steps"].append(tests)

        # 7. upstream regression tests against the installed patched wheel, in a venv WITHOUT nanoca
        if args.skip_upstream_regression:
            summary["steps"].append({"name": "14-upstream-regression", "status": "SKIPPED", "reason": "--skip-upstream-regression"})
        else:
            source_dir = find_patched_source(build_root, manifest)
            if source_dir is None:
                raise GateFailure(
                    f"patched upstream source tree with nanobot/channels/context.py not found under {build_root}"
                )
            summary["checks"]["patchedSourceDir"] = str(source_dir)
            upstream_tests_dir = evidence_dir / "upstream-tests"
            selectors = copy_upstream_tests(source_dir, upstream_tests_dir)
            if not selectors:
                raise GateFailure("no upstream channel test selectors found to copy")
            summary["checks"]["upstreamTestSelectors"] = selectors
            upstream_venv = evidence_dir / "venv-upstream"
            step = run_command(
                "14a-create-upstream-venv",
                [uv_bin, "venv", "--python", locked_python, "--seed", "--clear", str(upstream_venv)],
                logs_dir=logs_dir,
                cwd=REPO_ROOT,
                env=env_clean,
                timeout=args.timeout,
            )
            step["output"] = ""
            summary["steps"].append(step)
            up_bin = upstream_venv / ("Scripts" if os.name == "nt" else "bin")
            up_py = up_bin / ("python.exe" if os.name == "nt" else "python")
            for name, extra in (
                ("14b-upstream-install-wheel", [str(wheel)]),
                (
                    "14c-upstream-install-dev-tools",
                    [f"pytest=={toolchain['pytest']}", f"pytest-asyncio=={toolchain['pytest-asyncio']}"],
                ),
            ):
                step = run_command(
                    name,
                    [uv_bin, "pip", "install", "--python", str(up_py), *extra],
                    logs_dir=logs_dir,
                    cwd=REPO_ROOT,
                    env=env_clean,
                    timeout=args.timeout,
                )
                step["output"] = ""
                summary["steps"].append(step)
            # Upstream CI installs every optional channel SDK. For the selected
            # channel/manager regression tests only Feishu's lark-oapi is
            # actually exercised (verified: without it 1 test tries a live
            # optional-feature install); installing all channel SDKs one-by-one
            # is slow and network-heavy, so install the one required package
            # into the *upstream test* venv.
            step = run_command(
                "14c2-upstream-install-channel-deps",
                [uv_bin, "pip", "install", "--python", str(up_py), f"lark-oapi=={toolchain['lark-oapi']}"],
                logs_dir=logs_dir,
                cwd=REPO_ROOT,
                env=env_clean,
                timeout=args.timeout,
            )
            step["output"] = ""
            summary["steps"].append(step)
            toolchain_step = run_command(
                "14c3-verify-upstream-toolchain",
                [str(up_py), "-c", TOOLCHAIN_CODE, "nanobot-ai", "lark-oapi"],
                logs_dir=logs_dir,
                cwd=REPO_ROOT,
                env=env_test,
                timeout=args.timeout,
            )
            upstream_payload = parse_marker(toolchain_step["output"], "NANOCA_TOOLCHAIN_JSON=")
            toolchain_step["output"] = ""
            summary["steps"].append(toolchain_step)
            if not upstream_payload:
                raise GateFailure("upstream-toolchain check did not emit NANOCA_TOOLCHAIN_JSON")
            upstream_packages = upstream_payload.get("packages", {})
            for label, actual, expected in (
                ("python", upstream_payload.get("python"), locked_python),
                ("nanobot-ai", upstream_packages.get("nanobot-ai"), local_version),
                ("lark-oapi", upstream_packages.get("lark-oapi"), toolchain["lark-oapi"]),
            ):
                if actual != expected:
                    raise GateFailure(
                        f"upstream {label} version mismatch: actual={actual!r} expected={expected!r}"
                    )
            summary["checks"]["upstreamToolchain"] = upstream_payload
            summary["toolchain"]["upstreamRegression"] = upstream_payload
            reg = run_command(
                "14d-upstream-regression",
                [
                    str(up_py),
                    "-m",
                    "pytest",
                    *selectors,
                    "-q",
                    "-rs",
                    "-p",
                    "no:cacheprovider",
                    "-o",
                    "asyncio_default_fixture_loop_scope=function",
                ],
                logs_dir=logs_dir,
                cwd=upstream_tests_dir,
                env=env_test,
                timeout=args.timeout,
            )
            summary["checks"]["upstreamRegression"] = parse_pytest(reg["output"])
            reg["output"] = ""
            summary["steps"].append(reg)

        summary["ok"] = True
    except GateFailure as exc:
        summary["ok"] = False
        summary["failure"] = str(exc)
        print(f"VERIFY FAILED: {_SANITIZE(str(exc))}", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 - always produce a summary
        summary["ok"] = False
        summary["failure"] = f"{type(exc).__name__}: {exc}"
        print(f"VERIFY ERROR: {_SANITIZE(summary['failure'])}", file=sys.stderr)
    finally:
        summary["finishedAt"] = utc_now()
        summary = sanitize_value(summary)
        summary_path = evidence_dir / "verify-summary.json"
        summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(f"summary: {_SANITIZE(str(evidence_dir / 'verify-summary.json'))}")
    print(f"logs:    {_SANITIZE(str(logs_dir))}")
    if summary.get("wheel"):
        print(f"wheel:   {summary['wheel']['path']} sha256={summary['wheel']['sha256']}")
    for check_name in ("nanocaTests", "upstreamRegression"):
        if check_name in summary.get("checks", {}):
            print(f"{check_name}: {summary['checks'][check_name]}")
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
