"""Test-only compatibility shim isolating public Nanobot APIs used by Stage A.

Every import from the pinned ``nanobot-ai`` distribution that the Stage A
fixture tests need is routed through this module, so an upstream upgrade only
has a small, auditable surface to review. This module is not product code. Only public/declared extension APIs are
used:

* ``nanobot.channels.plugin`` / ``nanobot.channels.contracts`` -- the channel
  descriptor and setup contract used by the external fixture plugin;
* ``nanobot.channels.base`` / ``nanobot.channels.manager`` /
  ``nanobot.channels.registry`` -- channel runtime, manager and plugin
  discovery;
* ``nanobot.channels.ChannelRuntimeContext`` -- the generic channel-factory
  runtime context added by the minimal upstream patch (contract section 3);
* ``nanobot.bus.events`` / ``nanobot.bus.queue`` -- messages and the bus;
* ``nanobot.config.schema`` / ``nanobot.config.loader`` /
  ``nanobot.config.network`` / ``nanobot.config_base`` -- config helpers.

This module never imports private upstream internals, never monkeypatches or
mutates upstream modules, and never reimplements upstream behavior.
``ChannelManager``, ``ChannelRuntimeContext`` and the registry helpers are
resolved lazily so that importing the shim does not require the patched
channel runtime until it is actually used.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

from nanobot.bus.events import InboundMessage, OutboundMessage
from nanobot.bus.queue import MessageBus
from nanobot.channels.base import BaseChannel
from nanobot.channels.contracts import (
    ChannelFieldSpec,
    ChannelManagementSpec,
    ChannelSetupSpec,
)
from nanobot.channels.plugin import ChannelPlugin
from nanobot.config.loader import load_config
from nanobot.config.network import NetworkConfig
from nanobot.config.schema import Config
from nanobot.config_base import Base

if TYPE_CHECKING:
    from nanobot.channels import ChannelRuntimeContext
    from nanobot.channels.manager import ChannelManager
    from nanobot.channels.plugin import load_channel_package
    from nanobot.channels.registry import (
        discover_enabled,
        discover_plugins,
        load_channel_class,
        load_channel_plugin,
    )
    from nanobot.config.loader import get_config_path

_LAZY_IMPORTS: dict[str, tuple[str, str]] = {
    "ChannelManager": ("nanobot.channels.manager", "ChannelManager"),
    "ChannelRuntimeContext": ("nanobot.channels", "ChannelRuntimeContext"),
    "discover_enabled": ("nanobot.channels.registry", "discover_enabled"),
    "discover_plugins": ("nanobot.channels.registry", "discover_plugins"),
    "get_config_path": ("nanobot.config.loader", "get_config_path"),
    "load_channel_class": ("nanobot.channels.registry", "load_channel_class"),
    "load_channel_package": ("nanobot.channels.plugin", "load_channel_package"),
    "load_channel_plugin": ("nanobot.channels.registry", "load_channel_plugin"),
}


def __getattr__(name: str) -> Any:
    """Resolve lazily exported upstream symbols (PEP 562)."""
    target = _LAZY_IMPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attribute = target
    value = getattr(importlib.import_module(module_name), attribute)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted({*globals(), *_LAZY_IMPORTS})


__all__ = [
    "Base",
    "BaseChannel",
    "ChannelFieldSpec",
    "ChannelManagementSpec",
    "ChannelManager",
    "ChannelPlugin",
    "ChannelRuntimeContext",
    "ChannelSetupSpec",
    "Config",
    "InboundMessage",
    "MessageBus",
    "NetworkConfig",
    "OutboundMessage",
    "discover_enabled",
    "discover_plugins",
    "get_config_path",
    "load_channel_class",
    "load_channel_package",
    "load_channel_plugin",
    "load_config",
]
