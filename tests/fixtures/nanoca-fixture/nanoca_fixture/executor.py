"""Channel executor contracts for the NanoCA external channel fixture.

The executor is a NanoCA-owned abstraction: a channel receives an inbound
``ChannelEnvelope``, delegates it to an injected ``ChannelExecutor`` and
publishes the returned reply envelope on the upstream message bus. This module
deliberately imports nothing from Nanobot, so envelopes and executors can be
unit-tested in isolation from the channel runtime.

Stage A scope: transport-neutral message plumbing only. No SBI/CA business
semantics live here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class ChannelEnvelope:
    """One inbound chat message handed to a :class:`ChannelExecutor`.

    ``channel`` is the runtime channel name that received the message; it is
    empty when an envelope is constructed without channel context.
    """

    sender_id: str
    chat_id: str
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)
    channel: str = ""


@dataclass(frozen=True, slots=True)
class ChannelReply(ChannelEnvelope):
    """An executor reply envelope.

    A reply carries the same addressing fields as an inbound envelope. It is a
    ``ChannelEnvelope`` subtype so an executor may either return the original
    envelope unchanged (passthrough) or construct a new ``ChannelReply`` with
    transformed content, addressing and metadata.
    """


@runtime_checkable
class ChannelExecutor(Protocol):
    """Injected inbound-message executor used by the NanoCA fixture channel."""

    async def execute(self, envelope: ChannelEnvelope) -> ChannelEnvelope:
        """Return the reply envelope to publish on the Nanobot message bus."""
        ...


class PassthroughExecutor:
    """Default executor: returns the inbound envelope unchanged."""

    async def execute(self, envelope: ChannelEnvelope) -> ChannelEnvelope:
        return envelope


__all__ = [
    "ChannelEnvelope",
    "ChannelExecutor",
    "ChannelReply",
    "PassthroughExecutor",
]
