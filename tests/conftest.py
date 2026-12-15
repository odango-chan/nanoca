"""Shared pytest fixtures for the NanoCA Stage A test suite.

Every test runs with an isolated HOME/USERPROFILE/TMP/TEMP so the pinned
``nanobot-ai`` runtime can never read or write ``~/.nanobot``. Tests also pass
an explicit ``config_path`` under ``tmp_path`` to ``ChannelManager`` /
``ChannelRuntime``; the environment isolation is defence in depth for any
upstream helper that falls back to the default home.
"""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
STAGE_A_TOOLS = REPO_ROOT / "tools" / "stage-a"
if str(STAGE_A_TOOLS) not in sys.path:
    sys.path.insert(0, str(STAGE_A_TOOLS))


@pytest.fixture(autouse=True)
def isolated_user_environment(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Iterator[dict[str, Path]]:
    """Point user-home/temp environment variables at per-test temp dirs."""
    home = tmp_path / "home"
    temp = tmp_path / "tmp"
    home.mkdir()
    temp.mkdir()
    for key in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(key, str(home))
    for key in ("TMP", "TEMP"):
        monkeypatch.setenv(key, str(temp))
    # Host NANOBOT_* variables would otherwise override Config() defaults.
    for key in list(os.environ):
        if key.startswith("NANOBOT_"):
            monkeypatch.delenv(key, raising=False)
    yield {"home": home, "temp": temp}


@pytest.fixture
def make_config() -> Callable[..., Any]:
    """Build an upstream ``Config`` with the fixture channel enabled.

    ``websocket`` is explicitly disabled: it is the only built-in channel
    enabled by default, and starting it would bind a local listener and pull
    the WebUI gateway composition into these fixture tests.
    """
    from nanobot.config.schema import Config

    def _make(
        *,
        fixture_enabled: bool = True,
        allow_from: list[str] | None = None,
        extra_channels: dict[str, Any] | None = None,
    ) -> Config:
        channels: dict[str, Any] = {"websocket": {"enabled": False}}
        if extra_channels:
            channels.update(extra_channels)
        if fixture_enabled:
            channels["nanoca_fixture"] = {
                "enabled": True,
                "allowFrom": list(allow_from if allow_from is not None else ["*"]),
            }
        return Config.model_validate({"channels": channels})

    return _make


@pytest.fixture
def wait_until() -> Callable[..., Any]:
    """Return an async predicate poller for manager-dispatched effects."""

    async def _wait(
        predicate: Callable[[], bool],
        *,
        timeout: float = 5.0,
        interval: float = 0.01,
    ) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while not predicate():
            if loop.time() >= deadline:
                raise AssertionError(f"condition not met within {timeout}s")
            await asyncio.sleep(interval)

    return _wait
