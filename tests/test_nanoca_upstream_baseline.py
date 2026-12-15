"""NanoCA Stage A smoke tests for the pinned Nanobot upstream baseline.

These checks complement, and do not replace, the upstream Nanobot test suite.
They verify the recorded upstream pin, the presence of the imported tree and
license files, core module imports, real channel descriptor discovery and the
CLI entry point. They do not start an agent conversation or open a network
connection.
"""

from __future__ import annotations

import importlib
import json
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCK_PATH = REPO_ROOT / "upstream" / "nanobot.lock.json"
UPSTREAM_REPOSITORY = "https://github.com/HKUDS/nanobot"
UPSTREAM_TAG = "v0.5.0"
UPSTREAM_VERSION = "0.5.0"
UPSTREAM_SHA = "55265dcede0f97d79f2c68ad61aaa6164d4fe9b3"
SHA_PATTERN = re.compile(r"[0-9a-f]{40}")


def _load_lock() -> dict:
    assert LOCK_PATH.is_file(), f"missing upstream lock file: {LOCK_PATH}"
    return json.loads(LOCK_PATH.read_text(encoding="utf-8"))


def test_upstream_lock_records_pinned_release() -> None:
    lock = _load_lock()
    upstream = lock["upstream"]
    assert upstream["repository"] == UPSTREAM_REPOSITORY
    assert upstream["version"] == UPSTREAM_VERSION
    assert upstream["tag"] == UPSTREAM_TAG
    assert SHA_PATTERN.fullmatch(upstream["commit"])
    assert upstream["commit"] == UPSTREAM_SHA

    import_record = lock["import"]
    assert import_record["method"].startswith(
        "git merge --no-ff --allow-unrelated-histories"
    )
    assert UPSTREAM_SHA in import_record["method"]
    assert SHA_PATTERN.fullmatch(import_record["merge_commit"])
    assert SHA_PATTERN.fullmatch(import_record["base_commit"])

    license_record = lock["license"]
    assert license_record["upstream_license"] == "MIT"
    assert license_record["license_file"] == "LICENSE"
    assert license_record["third_party_notices"] == "THIRD_PARTY_NOTICES.md"
    assert license_record["modified"] is False


def test_upstream_tree_license_and_notices_are_present() -> None:
    for relative in (
        "nanobot",
        "tests",
        "pyproject.toml",
        "LICENSE",
        "THIRD_PARTY_NOTICES.md",
    ):
        assert (REPO_ROOT / relative).exists(), f"missing upstream path: {relative}"

    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'version = "{UPSTREAM_VERSION}"' in pyproject

    license_text = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
    assert license_text.startswith("MIT License")
    assert "Xubin Ren and the nanobot contributors" in license_text

    notices = (REPO_ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert notices.startswith("# Third-Party Notices")

    readme_snapshot = REPO_ROOT / "docs" / "upstream" / "nanobot-v0.5.0-README.md"
    assert readme_snapshot.is_file()
    assert "# nanobot" in readme_snapshot.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("module_name", "class_name"),
    [
        ("nanobot.agent.runner", "AgentRunner"),
        ("nanobot.agent.tools.registry", "ToolRegistry"),
        ("nanobot.agent.loop", "AgentLoop"),
        ("nanobot.channels.manager", "ChannelManager"),
    ],
)
def test_core_classes_import(module_name: str, class_name: str) -> None:
    module = importlib.import_module(module_name)
    assert isinstance(getattr(module, class_name), type)


def test_channel_plugin_registry_discovers_descriptors() -> None:
    from nanobot.channels.registry import discover_plugins

    plugins = discover_plugins()
    assert len(plugins) >= 15, f"too few channel descriptors discovered: {sorted(plugins)}"
    assert {"telegram", "slack", "feishu", "discord"} <= set(plugins)


def test_cli_entry_point_is_importable() -> None:
    from nanobot.cli.entry import main

    assert callable(main)
