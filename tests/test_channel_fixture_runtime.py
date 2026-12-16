"""Runtime loading and lifecycle of the external fixture through native ChannelManager."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from nanobot.bus.events import OutboundMessage
from nanobot.bus.queue import MessageBus
from nanobot.channels.manager import ChannelManager
from nanobot.config.schema import Config
from nanoca_fixture.config import FixtureConfig
from nanoca_fixture.runtime import FixtureChannel
from tests.support.channel_manager import start_manager, stop_manager
from tests.support.executor import PassthroughExecutor


def _manager(
    config: Config,
    bus: MessageBus,
    tmp_path: Path,
    **kwargs: Any,
) -> ChannelManager:
    return ChannelManager(
        config,
        bus,
        config_path=tmp_path / "config.json",
        **kwargs,
    )


@pytest.mark.asyncio
async def test_channel_manager_loads_fixture_through_factory_context(
    tmp_path: Path,
    make_config: Callable[..., Config],
) -> None:
    bus = MessageBus()
    config = make_config()
    manager = _manager(config, bus, tmp_path)

    assert manager.enabled_channels == ["nanoca_fixture"]
    assert manager.get_status()["nanoca_fixture"]["state"] == "stopped"
    channel = manager.get_channel("nanoca_fixture")
    assert isinstance(channel, FixtureChannel)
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
    assert context.bus is bus
    assert context.network is config.network
    assert context.services == {}


@pytest.mark.asyncio
async def test_channel_manager_skips_fixture_when_not_enabled(
    tmp_path: Path,
    make_config: Callable[..., Config],
) -> None:
    manager = _manager(make_config(fixture_enabled=False), MessageBus(), tmp_path)

    assert manager.get_channel("nanoca_fixture") is None
    assert manager.enabled_channels == []
    assert manager.get_status() == {}


@pytest.mark.asyncio
async def test_native_manager_start_and_stop_updates_fixture_status(
    tmp_path: Path,
    make_config: Callable[..., Config],
) -> None:
    manager = _manager(make_config(), MessageBus(), tmp_path)
    channel = manager.get_channel("nanoca_fixture")
    assert isinstance(channel, FixtureChannel)
    assert channel.is_running is False

    start_task = await start_manager(manager)
    assert channel.is_running is True
    await asyncio.wait_for(channel.wait_started(), timeout=1.0)

    status = manager.get_status()["nanoca_fixture"]
    assert status["enabled"] is True
    assert status["running"] is True
    assert status["state"] == "running"
    assert status["owner"] == "nanoca_fixture"
    assert status["instance_id"] == "default"
    assert "error" not in status

    await stop_manager(manager, start_task)
    assert channel.is_running is False
    status = manager.get_status()["nanoca_fixture"]
    assert status["enabled"] is True
    assert status["running"] is False
    assert status["state"] == "stopped"


@pytest.mark.asyncio
async def test_native_manager_outbound_dispatch_reaches_fixture_send(
    tmp_path: Path,
    make_config: Callable[..., Config],
    wait_until: Callable[..., Any],
) -> None:
    bus = MessageBus()
    manager = _manager(make_config(), bus, tmp_path)
    channel = manager.get_channel("nanoca_fixture")
    assert isinstance(channel, FixtureChannel)

    start_task = await start_manager(manager)
    try:
        outbound = OutboundMessage(
            channel="nanoca_fixture",
            chat_id="chat-1",
            content="outbound from native dispatcher",
        )
        await bus.publish_outbound(outbound)
        await wait_until(lambda: len(channel.outbound) == 1, timeout=5.0)
    finally:
        await stop_manager(manager, start_task)

    assert len(channel.outbound) == 1
    recorded = channel.outbound[0]
    assert recorded.channel == "nanoca_fixture"
    assert recorded.chat_id == "chat-1"
    assert recorded.content == "outbound from native dispatcher"


@pytest.mark.asyncio
async def test_native_manager_with_explicit_config_path_never_touches_default_home(
    tmp_path: Path,
    make_config: Callable[..., Config],
    isolated_user_environment: dict[str, Path],
) -> None:
    home = isolated_user_environment["home"]
    manager = _manager(make_config(), MessageBus(), tmp_path)
    start_task = await start_manager(manager)
    await stop_manager(manager, start_task)

    assert not (home / ".nanobot").exists()
