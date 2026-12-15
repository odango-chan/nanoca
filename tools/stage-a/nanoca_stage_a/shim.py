"""Minimal local-shim proof-of-concept for NanoCA Stage A.

This module exists to *measure* what a NanoCA-owned local shim can and cannot do
with the **public** Nanobot v0.5.0 channel surface, without monkeypatching,
without a fake ``nanobot.*`` package path, and without copying upstream source.

It is deliberately not the production adapter. The external fixture channel
is a separate test distribution under ``tests/fixtures/nanoca-fixture``. This
module is a Stage A engineering POC only; it is not part of the NanoCA product
package. It supports the integration-path probe (``nanoca_stage_a.probe``) and
its tests.

What the shim proves (all through public API):

1. A ``BaseChannel`` subclass and an executor can be constructed and wired
   together through the subclass constructor (``build_shim_channel``).
2. A pre-built channel can be placed in the public ``ChannelManager.channels``
   mapping after construction (``register_channel``); from then on start/stop,
   outbound dispatch and ``enabled_channels``/``get_channel`` are delegated to
   the upstream ``ChannelManager`` (``start_all``/``stop_all``).

What the shim cannot do (confirmed by the probe, not just asserted):

* It cannot make the upstream registry see the channel:
  ``nanobot.channels.registry.discover_plugins()`` only scans built-in channel
  packages in Nanobot v0.5.0, so a shim channel is absent from plugin discovery.
* It cannot be auto-loaded by a fresh ``ChannelManager`` from config, nor shown
  by ``nanobot plugins list`` / ``nanobot channels status`` / onboarding, because
  all of those consume the upstream registry.
* The upstream ``nanobot gateway`` constructs ``ChannelManager`` directly and
  exposes no channel-registration hook, so an upstream gateway cannot be made to
  load a shim channel without monkeypatching or duplicating gateway internals.
* There is no factory/runtime-context injection path: the injected executor is
  only reachable because NanoCA constructed the channel itself.

Stage A scope only: no SBI/CA business logic, no network transport.  The default
shim config authorises ``*`` solely so probe/test traffic can exercise inbound
handling; it is not a production default.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from nanobot.bus.events import OutboundMessage
from nanobot.bus.queue import MessageBus
from nanobot.channels.base import BaseChannel
from nanobot.channels.manager import ChannelManager
from nanobot.config.schema import Config

SHIM_CHANNEL_NAME = "nanoca_shim"
SHIM_CHANNEL_DISPLAY_NAME = "NanoCA Shim Probe"
SHIM_ENTRY_POINT_GROUP = "nanobot.channels"

SHIM_CAPABILITIES: tuple[str, ...] = (
    "construct a BaseChannel subclass with a constructor-injected executor using only public API",
    "inject the prebuilt channel into the public ChannelManager.channels mapping after construction",
    "delegate start/stop lifecycle to ChannelManager.start_all()/stop_all()",
    "delegate outbound dispatch and enabled_channels/get_channel bookkeeping to ChannelManager",
)

SHIM_LIMITATIONS: tuple[str, ...] = (
    "not visible to nanobot.channels.registry.discover_plugins() (built-in packages only on 0.5.0)",
    "not auto-loaded by a fresh ChannelManager from config",
    "not visible to `nanobot plugins list`, `nanobot channels status`, onboarding or WebUI discovery",
    "upstream `nanobot gateway` builds ChannelManager directly and exposes no channel-registration hook",
    "no factory/runtime-context/services injection: the executor is reachable only via direct construction",
)


@dataclass
class ShimEnvelope:
    """Tiny Stage-A message envelope passed through the injected executor."""

    sender_id: str
    chat_id: str
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class ShimExecutor(Protocol):
    """Minimal executor contract exercised by the shim POC (Stage A only)."""

    async def execute(self, envelope: ShimEnvelope) -> ShimEnvelope:
        """Transform one envelope and return the reply envelope."""


class PassthroughShimExecutor:
    """Default shim executor: records calls and returns the envelope unchanged."""

    def __init__(self) -> None:
        self.calls: list[ShimEnvelope] = []

    async def execute(self, envelope: ShimEnvelope) -> ShimEnvelope:
        self.calls.append(envelope)
        return envelope


class ShimChannel(BaseChannel):
    """Minimal blocking channel whose executor is injected through the constructor.

    ``start()`` blocks until ``stop()`` is called, mirroring the upstream channel
    lifecycle contract.  ``send()`` records outbound messages in memory; no
    network is involved.  ``receive()`` drives the injected executor and forwards
    the reply through the inherited ``_handle_message()`` hook, which is the
    protected extension method upstream channels use to publish to the bus.
    """

    name = SHIM_CHANNEL_NAME
    display_name = SHIM_CHANNEL_DISPLAY_NAME

    def __init__(
        self,
        config: Any,
        bus: MessageBus,
        *,
        executor: ShimExecutor,
        **kwargs: Any,
    ) -> None:
        if not callable(getattr(executor, "execute", None)):
            raise TypeError("executor must provide an async execute(envelope) method")
        super().__init__(config, bus, **kwargs)
        self.executor = executor
        self.sent: list[OutboundMessage] = []
        self.received: list[ShimEnvelope] = []
        self.start_count = 0
        self.stop_count = 0
        self._started = asyncio.Event()
        self._stop_requested = asyncio.Event()

    async def start(self) -> None:
        self.start_count += 1
        self._running = True
        self._started.set()
        try:
            await self._stop_requested.wait()
        finally:
            self._running = False

    async def stop(self) -> None:
        self.stop_count += 1
        self._running = False
        self._stop_requested.set()

    async def send(self, msg: OutboundMessage) -> None:
        self.sent.append(msg)

    async def receive(
        self,
        sender_id: str,
        chat_id: str,
        content: str,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        """Drive the injected executor, then publish the reply through the bus."""
        envelope = ShimEnvelope(
            sender_id=str(sender_id),
            chat_id=str(chat_id),
            content=content,
            metadata=dict(metadata or {}),
        )
        self.received.append(envelope)
        reply = await self.executor.execute(envelope)
        return await self._handle_message(
            reply.sender_id,
            reply.chat_id,
            reply.content,
            metadata=reply.metadata or None,
        )

    async def wait_started(self, timeout: float = 5.0) -> bool:
        try:
            await asyncio.wait_for(self._started.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            return False
        return True

    async def wait_for_sent(self, *, count: int = 1, timeout: float = 5.0) -> bool:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while len(self.sent) < count:
            remaining = deadline - loop.time()
            if remaining <= 0:
                return False
            await asyncio.sleep(min(0.02, remaining))
        return True


def build_shim_channel(
    *,
    executor: ShimExecutor | None = None,
    bus: MessageBus | None = None,
    config: Any | None = None,
) -> ShimChannel:
    """Construct a shim channel with an explicitly injected executor."""
    return ShimChannel(
        {"enabled": False, "allow_from": ["*"]} if config is None else config,
        bus if bus is not None else MessageBus(),
        executor=executor if executor is not None else PassthroughShimExecutor(),
    )


def build_shim_manager(
    *,
    config_path: Path | str,
    bus: MessageBus | None = None,
    extra_channels: dict[str, Any] | None = None,
) -> ChannelManager:
    """Build a ``ChannelManager`` through public API with a clean channel slate.

    The upstream default-enabled ``websocket`` channel is explicitly disabled so
    the manager starts empty and the only channel present is one injected by the
    shim.  ``bind_source_path`` keeps runtime data (delivery outbox) next to the
    given config path instead of the user's home directory.
    """
    channels: dict[str, Any] = {"websocket": {"enabled": False}}
    if extra_channels:
        channels.update(extra_channels)
    config = Config(channels=channels)
    path = Path(config_path)
    bind_source_path = getattr(config, "bind_source_path", None)
    if callable(bind_source_path):
        bind_source_path(path)
    return ChannelManager(
        config,
        bus if bus is not None else MessageBus(),
        config_path=path,
    )


def register_channel(manager: ChannelManager, channel: BaseChannel) -> None:
    """Register a prebuilt channel in the public ``ChannelManager.channels`` mapping.

    Lifecycle and dispatch stay owned by ``ChannelManager``.  No private manager
    attributes, monkeypatches or registry internals are touched.
    """
    manager.channels[channel.name] = channel


def shim_channel_discovered(name: str = SHIM_CHANNEL_NAME) -> bool:
    """Whether the upstream channel registry reports a shim channel (expected False)."""
    from nanobot.channels.registry import discover_plugins

    return name in discover_plugins()


def upstream_manager_autoloads(
    name: str = SHIM_CHANNEL_NAME,
    *,
    config_path: Path | str,
) -> bool:
    """Ask a fresh manager with the channel enabled in config whether it loads it."""
    manager = build_shim_manager(
        config_path=config_path,
        extra_channels={name: {"enabled": True, "allow_from": ["*"]}},
    )
    return manager.get_channel(name) is not None
