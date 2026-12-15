"""Lifecycle helpers that exercise the native Nanobot ChannelManager directly.

These helpers are test-only coordination utilities. They do not wrap or replace
ChannelManager behavior and are not shipped in the NanoCA distribution.
"""

from __future__ import annotations

import asyncio

from nanobot.channels.manager import ChannelManager


async def start_manager(
    manager: ChannelManager,
    *,
    timeout: float = 10.0,
) -> asyncio.Task[None]:
    """Start the native manager in the background and wait for channel readiness."""
    task = asyncio.create_task(manager.start_all(), name="nanoca-stage-a-test-manager")
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        if task.done():
            await task
            return task
        states = [entry.get("state") for entry in manager.get_status().values()]
        if not states or all(state in {"running", "failed"} for state in states):
            return task
        remaining = deadline - loop.time()
        if remaining <= 0:
            await stop_manager(manager, task)
            raise TimeoutError(f"ChannelManager did not become ready: {manager.get_status()!r}")
        await asyncio.sleep(min(0.01, remaining))


async def stop_manager(manager: ChannelManager, task: asyncio.Task[None]) -> None:
    """Stop channels through the native manager and join its start task."""
    try:
        await manager.stop_all()
    finally:
        if not task.done():
            task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
