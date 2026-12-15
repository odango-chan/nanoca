"""Thin wrapper around the upstream Nanobot ``ChannelManager``.

NanoCA does not reimplement channel lifecycle, dispatch, settings or discovery.
This wrapper only:

* constructs the upstream ``ChannelManager`` with an explicit ``config_path``
  (so callers never fall back to ``~/.nanobot``) and generic
  ``runtime_services`` (the only route for dependency injection);
* starts ``manager.start_all()`` as a background task and waits for readiness,
  mirroring ``nanobot gateway`` (``gateway_runtime`` runs
  ``asyncio.create_task(channels.start_all())`` while the process continues);
* stops with ``await manager.stop_all()`` and then cancels/awaits the start
  task.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from pathlib import Path
from types import TracebackType
from typing import Any

from nanoca.adapters.upstream import (
    BaseChannel,
    ChannelManager,
    Config,
    MessageBus,
)

_START_POLL_INTERVAL_S = 0.01
_DEFAULT_START_TIMEOUT_S = 10.0


class ChannelRuntime:
    """Own the lifecycle of one upstream ``ChannelManager`` for NanoCA."""

    def __init__(
        self,
        config: Config,
        bus: MessageBus | None = None,
        *,
        runtime_services: Mapping[str, object] | None = None,
        config_path: Path | str,
        start_timeout: float = _DEFAULT_START_TIMEOUT_S,
    ) -> None:
        if config_path is None:
            raise ValueError(
                "ChannelRuntime requires an explicit config_path so the runtime "
                "never falls back to ~/.nanobot"
            )
        self.config = config
        self.bus = bus if bus is not None else MessageBus()
        self.config_path = Path(config_path).expanduser().resolve(strict=False)
        self.runtime_services: dict[str, object] = dict(runtime_services or {})
        self.start_timeout = start_timeout
        # Upstream ChannelManager owns channel construction, lifecycle, dispatch
        # and settings. runtime_services reach channel factories only through
        # ChannelRuntimeContext.services.
        self.manager = ChannelManager(
            config,
            self.bus,
            runtime_services=self.runtime_services,
            config_path=self.config_path,
        )
        self._start_task: asyncio.Task[None] | None = None

    @property
    def enabled_channels(self) -> list[str]:
        """Runtime channel names currently owned by the upstream manager."""
        return list(self.manager.enabled_channels)

    def get_channel(self, name: str) -> BaseChannel | None:
        """Return the upstream channel object registered under ``name``."""
        return self.manager.get_channel(name)

    def get_status(self) -> dict[str, Any]:
        """Return the upstream lifecycle status map (enabled/running/state/...)."""
        return self.manager.get_status()

    async def start(self) -> None:
        """Start channels in a background task and return once they are ready.

        ``ChannelManager.start_all()`` awaits every channel's long-running
        ``start()``; a blocking channel (like the fixture) therefore keeps the
        manager's start coroutine alive until shutdown. Mirroring the upstream
        gateway, this wrapper runs ``start_all()`` as an asyncio task and waits
        until every configured channel reports ``running`` or ``failed`` (or
        the manager start task finishes), so callers never block forever.
        Per-channel failures are reported through :meth:`get_status`; they do
        not raise here.
        """
        if self._start_task is None:
            self._start_task = asyncio.create_task(
                self.manager.start_all(),
                name="nanoca-channel-runtime",
            )
        await self._wait_until_started()

    async def stop(self) -> None:
        """Stop all channels through the upstream manager, then join the task."""
        task, self._start_task = self._start_task, None
        try:
            await self.manager.stop_all()
        finally:
            if task is not None:
                if not task.done():
                    task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                except Exception:
                    # start_all failures are surfaced by start(); do not let
                    # them mask a stop error or break cleanup.
                    pass

    async def _wait_until_started(self) -> None:
        task = self._start_task
        assert task is not None
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.start_timeout
        while True:
            if task.done():
                # Propagate unexpected manager failures; per-channel failures
                # are visible through get_status() instead.
                await task
                return
            states = [entry.get("state") for entry in self.manager.get_status().values()]
            if states and all(state in {"running", "failed"} for state in states):
                return
            remaining = deadline - loop.time()
            if remaining <= 0:
                status = self.manager.get_status()
                await self.stop()
                raise TimeoutError(
                    f"Timed out waiting for channels to start; status={status!r}"
                )
            await asyncio.sleep(min(_START_POLL_INTERVAL_S, remaining))

    async def __aenter__(self) -> "ChannelRuntime":
        await self.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.stop()


__all__ = ["ChannelRuntime"]
