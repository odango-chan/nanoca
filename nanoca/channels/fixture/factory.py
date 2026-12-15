"""Channel factory for the NanoCA fixture channel.

The patched upstream ``ChannelManager`` calls ``create_channel(context)`` when
a plugin declares a ``factory``. Executor dependency injection happens here:
the host-supplied ``executor`` service is resolved from ``context.services``,
or a stateless ``PassthroughExecutor`` is used when nothing was injected. No
module globals are used, so independent runtimes cannot share executors.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from nanoca.adapters.executor import ChannelExecutor, PassthroughExecutor
from nanoca.adapters.upstream import ChannelRuntimeContext
from nanoca.channels.fixture.runtime import FixtureChannel

EXECUTOR_SERVICE = "executor"


def _resolve_executor(services: Mapping[str, object]) -> ChannelExecutor:
    """Return the injected executor service, or the default passthrough one.

    The service must expose a callable ``execute`` member. Awaitability of the
    result is enforced when :meth:`FixtureChannel.receive` invokes it, which
    also keeps async mock objects and callable executors working.
    """
    executor = services.get(EXECUTOR_SERVICE)
    if executor is None:
        return PassthroughExecutor()
    execute = getattr(executor, "execute", None)
    if not callable(execute):
        raise TypeError(
            "runtime service 'executor' must provide a callable async "
            f"execute(envelope) method; got {type(executor).__name__}"
        )
    return cast(ChannelExecutor, executor)


def create_channel(context: ChannelRuntimeContext) -> FixtureChannel:
    """Build the fixture channel for one upstream runtime context."""
    services = getattr(context, "services", None) or {}
    executor = _resolve_executor(services)
    return FixtureChannel(
        context.channel_config,
        context.bus,
        executor=executor,
        context=context,
    )


__all__ = ["EXECUTOR_SERVICE", "create_channel"]
