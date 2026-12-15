"""Executor dependency injection for the external fixture channel."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest

from nanoca.adapters.executor import (
    ChannelEnvelope,
    ChannelExecutor,
    ChannelReply,
    PassthroughExecutor,
)
from nanoca.adapters.upstream import (
    ChannelRuntimeContext,
    Config,
    MessageBus,
)
from nanoca.channels.fixture.factory import create_channel
from nanoca.channels.fixture.runtime import FixtureChannel
from nanoca.runtime import ChannelRuntime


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
    """Callable ``execute`` that is not async; rejected when receive() awaits."""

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
        "user-1",
        "chat-1",
        "hello",
        "nanoca_fixture",
    )


def test_create_channel_resolves_injected_executor_from_context_services(
    make_config: Callable[..., Config],
) -> None:
    injected = RecordingTransformExecutor("direct")
    config = make_config()
    context = _context(config, services=MappingProxyType({"executor": injected}))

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
async def test_injected_executor_transforms_content_addressing_and_metadata_on_bus(
    tmp_path: Path,
    make_config: Callable[..., Config],
) -> None:
    injected = RecordingTransformExecutor("executor")
    config = make_config()
    bus = MessageBus()
    runtime = ChannelRuntime(
        config,
        bus,
        runtime_services={"executor": injected},
        config_path=tmp_path / "config.json",
    )
    await asyncio.wait_for(runtime.start(), timeout=10.0)
    try:
        channel = runtime.get_channel("nanoca_fixture")
        assert isinstance(channel, FixtureChannel)
        assert channel.executor is injected
        assert channel.context is not None
        assert channel.context.services["executor"] is injected

        accepted = await channel.receive(
            "user-1",
            "chat-1",
            "hello",
            metadata={"origin": "unit-test"},
        )
        assert accepted is True
        inbound = await asyncio.wait_for(bus.consume_inbound(), timeout=2.0)
    finally:
        await asyncio.wait_for(runtime.stop(), timeout=10.0)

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
async def test_default_passthrough_executor_publishes_unchanged_inbound_message(
    tmp_path: Path,
    make_config: Callable[..., Config],
) -> None:
    runtime = ChannelRuntime(
        make_config(),
        MessageBus(),
        config_path=tmp_path / "config.json",
    )
    await asyncio.wait_for(runtime.start(), timeout=10.0)
    try:
        channel = runtime.get_channel("nanoca_fixture")
        assert isinstance(channel, FixtureChannel)
        assert isinstance(channel.executor, PassthroughExecutor)
        accepted = await channel.receive("alice", "chat-42", "unchanged payload")
        assert accepted is True
        inbound = await asyncio.wait_for(runtime.bus.consume_inbound(), timeout=2.0)
    finally:
        await asyncio.wait_for(runtime.stop(), timeout=10.0)

    assert inbound.channel == "nanoca_fixture"
    assert inbound.sender_id == "alice"
    assert inbound.chat_id == "chat-42"
    assert inbound.content == "unchanged payload"
    assert inbound.metadata == {}


@pytest.mark.asyncio
async def test_receive_rejects_non_awaitable_executor_result(
    tmp_path: Path,
    make_config: Callable[..., Config],
) -> None:
    runtime = ChannelRuntime(
        make_config(),
        MessageBus(),
        runtime_services={"executor": SyncExecutor()},
        config_path=tmp_path / "config.json",
    )
    await asyncio.wait_for(runtime.start(), timeout=10.0)
    try:
        channel = runtime.get_channel("nanoca_fixture")
        assert isinstance(channel, FixtureChannel)
        with pytest.raises(TypeError, match="awaitable"):
            await channel.receive("user-1", "chat-1", "hello")
        assert runtime.bus.inbound_size == 0
    finally:
        await asyncio.wait_for(runtime.stop(), timeout=10.0)


@pytest.mark.asyncio
async def test_independent_runtimes_do_not_share_executors_or_buses(
    tmp_path: Path,
    make_config: Callable[..., Config],
) -> None:
    executor_a = RecordingTransformExecutor("A")
    executor_b = RecordingTransformExecutor("B")
    runtime_a = ChannelRuntime(
        make_config(),
        MessageBus(),
        runtime_services={"executor": executor_a},
        config_path=tmp_path / "a" / "config.json",
    )
    runtime_b = ChannelRuntime(
        make_config(),
        MessageBus(),
        runtime_services={"executor": executor_b},
        config_path=tmp_path / "b" / "config.json",
    )
    await asyncio.gather(
        asyncio.wait_for(runtime_a.start(), timeout=10.0),
        asyncio.wait_for(runtime_b.start(), timeout=10.0),
    )
    try:
        channel_a = runtime_a.get_channel("nanoca_fixture")
        channel_b = runtime_b.get_channel("nanoca_fixture")
        assert isinstance(channel_a, FixtureChannel)
        assert isinstance(channel_b, FixtureChannel)
        assert channel_a is not channel_b
        assert channel_a.executor is executor_a
        assert channel_b.executor is executor_b

        await channel_a.receive("user-1", "chat-1", "one")
        await channel_b.receive("user-1", "chat-1", "two")
        inbound_a = await asyncio.wait_for(runtime_a.bus.consume_inbound(), timeout=2.0)
        inbound_b = await asyncio.wait_for(runtime_b.bus.consume_inbound(), timeout=2.0)
    finally:
        await asyncio.gather(
            asyncio.wait_for(runtime_a.stop(), timeout=10.0),
            asyncio.wait_for(runtime_b.stop(), timeout=10.0),
        )

    assert inbound_a.content == "A|one"
    assert inbound_b.content == "B|two"
    assert runtime_a.bus.inbound_size == 0
    assert runtime_b.bus.inbound_size == 0
    assert channel_a.outbound == []
    assert channel_b.outbound == []
    assert [envelope.content for envelope in executor_a.envelopes] == ["one"]
    assert [envelope.content for envelope in executor_b.envelopes] == ["two"]
