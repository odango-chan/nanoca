"""Runtime channel for ``nanoca_fixture``.

Stage A fixture only: a network-free channel with an executor dependency
injected through the channel factory. It never reaches for a global executor
and contains no SBI/CA business logic.
"""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Mapping
from typing import Any

from nanobot.bus.events import OutboundMessage
from nanobot.bus.queue import MessageBus
from nanobot.channels.base import BaseChannel
from nanobot.channels.context import ChannelRuntimeContext
from nanoca_fixture.config import FixtureConfig
from nanoca_fixture.executor import ChannelEnvelope, ChannelExecutor


class FixtureChannel(BaseChannel):
    """In-memory external channel used to prove out-of-tree adapter plumbing."""

    name = "nanoca_fixture"
    display_name = "NanoCA Fixture Channel"

    def __init__(
        self,
        config: FixtureConfig | Mapping[str, Any] | None,
        bus: MessageBus,
        *,
        executor: ChannelExecutor,
        context: ChannelRuntimeContext | None = None,
    ) -> None:
        if isinstance(config, FixtureConfig):
            parsed = config
        else:
            parsed = FixtureConfig.model_validate(dict(config) if config is not None else {})
        network = context.network if context is not None else None
        super().__init__(parsed, bus, network=network)
        self.executor = executor
        self.context = context
        self.outbound: list[OutboundMessage] = []
        self._started_event = asyncio.Event()
        self._stop_event = asyncio.Event()

    @property
    def started_event(self) -> asyncio.Event:
        """Event set once :meth:`start` has entered its blocking wait."""
        return self._started_event

    async def start(self) -> None:
        """Mark running and block until :meth:`stop` is called.

        Upstream ``ChannelManager.start_all()`` treats ``start()`` as a
        long-running coroutine run in a per-channel task. The started event
        lets the NanoCA runtime (and tests) observe readiness without polling
        private manager internals.
        """
        self._stop_event.clear()
        self._started_event.clear()
        self._running = True
        self._started_event.set()
        try:
            await self._stop_event.wait()
        finally:
            self._running = False

    async def stop(self) -> None:
        """Clear the running flag and unblock :meth:`start`."""
        self._running = False
        self._stop_event.set()

    async def wait_started(self, timeout: float | None = None) -> None:
        """Wait until :meth:`start` has marked the channel running."""
        if timeout is None:
            await self._started_event.wait()
            return
        await asyncio.wait_for(self._started_event.wait(), timeout)

    async def send(self, msg: OutboundMessage) -> None:
        """Record an outbound message; this fixture has no network transport."""
        self.outbound.append(msg)

    async def receive(
        self,
        sender_id: str,
        chat_id: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        """Drive the injected executor for one inbound message.

        Builds a ``ChannelEnvelope``, awaits the injected executor and
        publishes the reply through ``BaseChannel._handle_message`` (which
        applies ``allowFrom`` and puts the message on the upstream
        ``MessageBus``). Returns True only when the inbound bus accepts it.
        """
        envelope = ChannelEnvelope(
            sender_id=str(sender_id),
            chat_id=str(chat_id),
            content=content,
            metadata=dict(metadata or {}),
            channel=self.name,
        )
        result = self.executor.execute(envelope)
        if not inspect.isawaitable(result):
            raise TypeError(
                "executor.execute() must be an async callable returning an "
                f"awaitable (got {type(result).__name__})"
            )
        reply = await result
        return await self._handle_message(
            reply.sender_id,
            reply.chat_id,
            reply.content,
            metadata=reply.metadata or None,
        )


__all__ = ["FixtureChannel"]
