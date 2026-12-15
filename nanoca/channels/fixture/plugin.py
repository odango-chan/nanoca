"""Dependency-free Nanobot channel descriptor for the NanoCA fixture channel.

This module intentionally imports only the public channel descriptor types. It
must stay importable during plugin discovery without loading the channel
runtime, the executor, Pydantic or any optional platform SDK.
"""

from __future__ import annotations

from nanobot.channels.contracts import (
    ChannelFieldSpec,
    ChannelManagementSpec,
    ChannelSetupSpec,
)
from nanobot.channels.plugin import ChannelPlugin

PLUGIN = ChannelPlugin(
    name="nanoca_fixture",
    display_name="NanoCA Fixture Channel",
    runtime="nanoca.channels.fixture.runtime:FixtureChannel",
    factory="nanoca.channels.fixture.factory:create_channel",
    setup=ChannelSetupSpec(
        fields={"allowFrom": ChannelFieldSpec(kind="list")},
    ),
    management=ChannelManagementSpec(),
    default_enabled=False,
)

__all__ = ["PLUGIN"]
