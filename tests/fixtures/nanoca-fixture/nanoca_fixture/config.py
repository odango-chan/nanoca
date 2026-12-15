"""Configuration model for the NanoCA fixture channel."""

from __future__ import annotations

from pydantic import Field

from nanoca.adapters.upstream import Base


class FixtureConfig(Base):
    """Channel config for ``nanoca_fixture``.

    ``Base`` accepts both camelCase (``allowFrom``, as written in the channel
    setup contract) and snake_case (``allow_from``) keys, matching the upstream
    channel-config convention.
    """

    enabled: bool = False
    allow_from: list[str] = Field(default_factory=list)


__all__ = ["FixtureConfig"]
