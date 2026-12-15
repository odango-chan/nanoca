"""Runtime loading and lifecycle of the external fixture channel via ChannelRuntime."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from nanoca.adapters.executor import PassthroughExecutor
from nanoca.adapters.upstream import (
    ChannelManager,
    Config,
    MessageBus,
    OutboundMessage,
)
from nanoca.channels.fixture.config import FixtureConfig
from nanoca.channels.fixture.runtime import FixtureChannel
from nanoca.runtime import ChannelRuntime


def _runtime(config: Config, tmp_path: Path, **kwargs: Any) -> ChannelRuntime:
    return ChannelRuntime(
        config,
        MessageBus(),
        config_path=tmp_path / "config.json",
        **kwargs,
    )


@pytest.mark.asyncio
async def test_runtime_loads_fixture_channel_through_factory_context(
    tmp_path: Path,
    make_config: Callable[..., Config],
) -> None:
    config = make_config()
    runtime = _runtime(config, tmp_path)

    assert isinstance(runtime.manager, ChannelManager)
    assert runtime.enabled_channels == ["nanoca_fixture"]
    assert runtime.config_path == (tmp_path / "config.json").resolve()

    channel = runtime.get_channel("nanoca_fixture")
    assert isinstance(channel, FixtureChannel)
    assert runtime.manager.get_channel("nanoca_fixture") is channel
    assert channel.name == "nanoca_fixture"

    assert isinstance(channel.config, FixtureConfig)
    assert channel.config.enabled is True
    assert channel.config.allow_from == ["*"]
    assert isinstance(channel.executor, PassthroughExecutor)

    context = channel.context
    assert context is not None
    assert context.channel_name == "nanoca_fixture"
    assert context.runtime_name == "nanoca_fixture"
    assert context.channel_config == {"enabled": True, "allowFrom": ["*"]}
    assert context.bus is runtime.bus
    assert context.network is config.network
    assert context.services == {}


@pytest.mark.asyncio
async def test_runtime_skips_fixture_when_not_enabled(
    tmp_path: Path,
    make_config: Callable[..., Config],
) -> None:
    runtime = _runtime(make_config(fixture_enabled=False), tmp_path)

    assert runtime.get_channel("nanoca_fixture") is None
    assert runtime.enabled_channels == []

    await asyncio.wait_for(runtime.start(), timeout=10.0)
    assert runtime.get_channel("nanoca_fixture") is None
    await asyncio.wait_for(runtime.stop(), timeout=10.0)


@pytest.mark.asyncio
async def test_start_returns_when_fixture_running_and_stop_updates_status(
    tmp_path: Path,
    make_config: Callable[..., Config],
) -> None:
    runtime = _runtime(make_config(), tmp_path)
    channel = runtime.get_channel("nanoca_fixture")
    assert isinstance(channel, FixtureChannel)
    assert channel.is_running is False
    assert runtime.get_status()["nanoca_fixture"]["state"] == "stopped"

    # start() must return even though FixtureChannel.start() blocks until stop.
    await asyncio.wait_for(runtime.start(), timeout=10.0)
    assert channel.is_running is True
    await asyncio.wait_for(channel.wait_started(), timeout=1.0)

    status = runtime.get_status()["nanoca_fixture"]
    assert status["enabled"] is True
    assert status["running"] is True
    assert status["state"] == "running"
    assert status["owner"] == "nanoca_fixture"
    assert status["instance_id"] == "default"
    assert "error" not in status

    await asyncio.wait_for(runtime.stop(), timeout=10.0)
    assert channel.is_running is False
    status = runtime.get_status()["nanoca_fixture"]
    assert status["enabled"] is True
    assert status["running"] is False
    assert status["state"] == "stopped"


@pytest.mark.asyncio
async def test_async_context_manager_starts_and_stops(
    tmp_path: Path,
    make_config: Callable[..., Config],
) -> None:
    runtime = _runtime(make_config(), tmp_path)
    async with runtime as running:
        assert running is runtime
        channel = runtime.get_channel("nanoca_fixture")
        assert isinstance(channel, FixtureChannel)
        assert channel.is_running is True
        assert runtime.get_status()["nanoca_fixture"]["state"] == "running"

    assert channel.is_running is False
    assert runtime.get_status()["nanoca_fixture"]["state"] == "stopped"


@pytest.mark.asyncio
async def test_manager_outbound_dispatch_reaches_fixture_send(
    tmp_path: Path,
    make_config: Callable[..., Config],
    wait_until: Callable[..., Any],
) -> None:
    runtime = _runtime(make_config(), tmp_path)
    channel = runtime.get_channel("nanoca_fixture")
    assert isinstance(channel, FixtureChannel)

    await asyncio.wait_for(runtime.start(), timeout=10.0)
    try:
        outbound = OutboundMessage(
            channel="nanoca_fixture",
            chat_id="chat-1",
            content="outbound from upstream dispatcher",
        )
        await runtime.bus.publish_outbound(outbound)
        await wait_until(lambda: len(channel.outbound) == 1, timeout=5.0)
    finally:
        await asyncio.wait_for(runtime.stop(), timeout=10.0)

    assert len(channel.outbound) == 1
    recorded = channel.outbound[0]
    assert isinstance(recorded, OutboundMessage)
    assert recorded.channel == "nanoca_fixture"
    assert recorded.chat_id == "chat-1"
    assert recorded.content == "outbound from upstream dispatcher"


@pytest.mark.asyncio
async def test_runtime_with_explicit_config_path_never_touches_default_home(
    tmp_path: Path,
    make_config: Callable[..., Config],
    isolated_user_environment: dict[str, Path],
) -> None:
    home = isolated_user_environment["home"]
    runtime = _runtime(make_config(), tmp_path)

    await asyncio.wait_for(runtime.start(), timeout=10.0)
    await asyncio.wait_for(runtime.stop(), timeout=10.0)

    assert not (home / ".nanobot").exists()
