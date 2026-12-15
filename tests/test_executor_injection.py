"""Runtime-services dependency injection through the native ChannelManager."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest

from nanobot.bus.queue import MessageBus
from nanobot.channels.manager import ChannelManager
from nanobot.config.schema import Config
from nanoca_fixture.factory import create_channel
from nanoca_fixture.runtime import FixtureChannel
from tests.support.channel_manager import start_manager, stop_manager
from tests.support.executor import (
    ChannelEnvelope,
    ChannelExecutor,
    ChannelReply,
    PassthroughExecutor,
)
from tests.support.upstream import ChannelRuntimeContext


class RecordingTransformExecutor:
    """Test executor: records envelopes and rewrites reply content/addressing."""

    def __init__(self, prefix: str = "executor") -> None:
        self.prefix = prefix
        self.envelopes: list[ChannelEnvelope] = []

    async def execute(self, envelope: ChannelEnvelope) -> ChannelReply:
        self.envelopes.append(envelope)
        return ChannelReply(
            sender_id=f"{self.prefix}:{envelope.sender_id}",
            chat_id=f"{self.prefix}:{envelope.chat_id}",
            content=f"{self.prefix}|{envelope.content}",
            metadata={**envelope.metadata, "executed_by": self.prefix},
            channel=envelope.channel,
        )


class SyncExecutor:
    """Callable execute method that is not async; rejected by the fixture."""

    def execute(self, envelope: ChannelEnvelope) -> ChannelEnvelope:
        return envelope


def _context(
    config: Config,
    *,
    services: Any,
    channel_config: dict[str, Any] | None = None,
) -> ChannelRuntimeContext:
    return ChannelRuntimeContext(
        config=config,
        bus=MessageBus(),
        channel_config=channel_config or {"enabled": True, "allowFrom": ["*"]},
        channel_name="nanoca_fixture",
        runtime_name="nanoca_fixture",
        network=config.network,
        services=services,
    )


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
async def test_passthrough_executor_returns_the_same_envelope() -> None:
    envelope = ChannelEnvelope(
        sender_id="user-1",
        chat_id="chat-1",
        content="hello",
        metadata={"origin": "unit-test"},
        channel="nanoca_fixture",
    )
    reply = await PassthroughExecutor().execute(envelope)
    assert reply is envelope


def test_executor_protocol_is_runtime_checkable_and_reply_is_an_envelope() -> None:
    assert isinstance(PassthroughExecutor(), ChannelExecutor)
    assert isinstance(RecordingTransformExecutor(), ChannelExecutor)
    assert not isinstance(object(), ChannelExecutor)

    reply = ChannelReply(
        sender_id="user-1",
        chat_id="chat-1",
        content="hello",
        metadata={"k": "v"},
        channel="nanoca_fixture",
    )
    assert isinstance(reply, ChannelEnvelope)
    assert (reply.sender_id, reply.chat_id, reply.content, reply.channel) == (
        "user-1", "chat-1", "hello", "nanoca_fixture"
    )


def test_create_channel_resolves_injected_executor_from_context_services(
    make_config: Callable[..., Config],
) -> None:
    injected = RecordingTransformExecutor("direct")
    context = _context(
        make_config(),
        services=MappingProxyType({"executor": injected}),
    )

    channel = create_channel(context)
    assert isinstance(channel, FixtureChannel)
    assert channel.name == "nanoca_fixture"
    assert channel.executor is injected
    assert channel.context is context
    assert channel.bus is context.bus
    assert channel.network is context.network
    assert channel.config.allow_from == ["*"]


def test_create_channel_defaults_to_passthrough_without_executor_service(
    make_config: Callable[..., Config],
) -> None:
    context = _context(make_config(), services=MappingProxyType({}))
    channel = create_channel(context)
    assert isinstance(channel.executor, PassthroughExecutor)


def test_create_channel_rejects_service_without_callable_execute(
    make_config: Callable[..., Config],
) -> None:
    context = _context(make_config(), services={"executor": object()})
    with pytest.raises(TypeError, match="executor"):
        create_channel(context)


@pytest.mark.asyncio
async def test_native_channel_manager_runtime_services_reach_fixture_factory_and_executor(
    tmp_path: Path,
    make_config: Callable[..., Config],
) -> None:
    injected = RecordingTransformExecutor("executor")
    config = make_config()
    bus = MessageBus()
    manager = _manager(
        config,
        bus,
        tmp_path,
        runtime_services={"executor": injected},
    )
    channel = manager.get_channel("nanoca_fixture")
    assert isinstance(channel, FixtureChannel)
    assert channel.executor is injected
    assert channel.context is not None
    assert channel.context.services["executor"] is injected

    start_task = await start_manager(manager)
    try:
        accepted = await channel.receive(
            "user-1",
            "chat-1",
            "hello",
            metadata={"origin": "unit-test"},
        )
        assert accepted is True
        inbound = await asyncio.wait_for(bus.consume_inbound(), timeout=2.0)
    finally:
        await stop_manager(manager, start_task)

    assert injected.envelopes == [
        ChannelEnvelope(
            sender_id="user-1",
            chat_id="chat-1",
            content="hello",
            metadata={"origin": "unit-test"},
            channel="nanoca_fixture",
        )
    ]
    assert inbound.channel == "nanoca_fixture"
    assert inbound.sender_id == "executor:user-1"
    assert inbound.chat_id == "executor:chat-1"
    assert inbound.content == "executor|hello"
    assert inbound.metadata == {"origin": "unit-test", "executed_by": "executor"}
    assert bus.inbound_size == 0


@pytest.mark.asyncio
async def test_native_channel_manager_uses_default_passthrough_executor(
    tmp_path: Path,
    make_config: Callable[..., Config],
) -> None:
    bus = MessageBus()
    manager = _manager(make_config(), bus, tmp_path)
    channel = manager.get_channel("nanoca_fixture")
    assert isinstance(channel, FixtureChannel)
    assert isinstance(channel.executor, PassthroughExecutor)

    start_task = await start_manager(manager)
    try:
        accepted = await channel.receive("alice", "chat-42", "unchanged payload")
        assert accepted is True
        inbound = await asyncio.wait_for(bus.consume_inbound(), timeout=2.0)
    finally:
        await stop_manager(manager, start_task)

    assert inbound.channel == "nanoca_fixture"
    assert inbound.sender_id == "alice"
    assert inbound.chat_id == "chat-42"
    assert inbound.content == "unchanged payload"
    assert inbound.metadata == {}
    assert bus.inbound_size == 0


@pytest.mark.asyncio
async def test_native_channel_manager_keeps_runtime_services_isolated_between_instances(
    tmp_path: Path,
    make_config: Callable[..., Config],
) -> None:
    executor_a = RecordingTransformExecutor("A")
    executor_b = RecordingTransformExecutor("B")
    bus_a = MessageBus()
    bus_b = MessageBus()
    manager_a = _manager(
        make_config(), bus_a, tmp_path / "a", runtime_services={"executor": executor_a}
    )
    manager_b = _manager(
        make_config(), bus_b, tmp_path / "b", runtime_services={"executor": executor_b}
    )
    task_a, task_b = await asyncio.gather(
        start_manager(manager_a),
        start_manager(manager_b),
    )
    try:
        channel_a = manager_a.get_channel("nanoca_fixture")
        channel_b = manager_b.get_channel("nanoca_fixture")
        assert isinstance(channel_a, FixtureChannel)
        assert isinstance(channel_b, FixtureChannel)
        assert channel_a is not channel_b
        assert channel_a.executor is executor_a
        assert channel_b.executor is executor_b

        await channel_a.receive("user-1", "chat-1", "one")
        await channel_b.receive("user-1", "chat-1", "two")
        inbound_a = await asyncio.wait_for(bus_a.consume_inbound(), timeout=2.0)
        inbound_b = await asyncio.wait_for(bus_b.consume_inbound(), timeout=2.0)
    finally:
        await asyncio.gather(
            stop_manager(manager_a, task_a),
            stop_manager(manager_b, task_b),
        )

    assert inbound_a.content == "A|one"
    assert inbound_b.content == "B|two"
    assert bus_a.inbound_size == 0
    assert bus_b.inbound_size == 0
    assert channel_a.outbound == []
    assert channel_b.outbound == []
    assert [envelope.content for envelope in executor_a.envelopes] == ["one"]
    assert [envelope.content for envelope in executor_b.envelopes] == ["two"]


@pytest.mark.asyncio
async def test_receive_rejects_non_awaitable_executor_result(
    tmp_path: Path,
    make_config: Callable[..., Config],
) -> None:
    bus = MessageBus()
    manager = _manager(
        make_config(),
        bus,
        tmp_path,
        runtime_services={"executor": SyncExecutor()},
    )
    channel = manager.get_channel("nanoca_fixture")
    assert isinstance(channel, FixtureChannel)

    start_task = await start_manager(manager)
    try:
        with pytest.raises(TypeError, match="awaitable"):
            await channel.receive("user-1", "chat-1", "hello")
        assert manager.get_status()["nanoca_fixture"]["state"] == "running"
        assert bus.inbound_size == 0
    finally:
        await stop_manager(manager, start_task)
