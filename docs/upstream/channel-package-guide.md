# Out-of-tree channel packages

This guide records the generic external-channel extension contract supplied by
NanoCA's pinned Nanobot build. It is an upstream integration reference, not a
CA-specific plugin or runtime design.

## Discovery

A channel may ship in its own Python distribution rather than under
`nanobot/channels/<channel>/`. Nanobot discovers external channels through the
`nanobot.channels` entry-point group.

The distribution declares one `ChannelPlugin` descriptor:

```toml
[project.entry-points."nanobot.channels"]
webhook = "example_channels.webhook.plugin:PLUGIN"
```

The entry-point name must equal `ChannelPlugin.name`, and the target must
resolve to a `ChannelPlugin` instance.

- Invalid entry points are logged and skipped; one invalid package must not
  prevent discovery of other channels.
- Built-in packages keep precedence if an external entry point uses the same
  name.
- Filtered discovery, such as `load_channel_plugin(name)` or
  `discover_plugins({name})`, loads only the requested entry point.

The descriptor module should remain lightweight. Runtime, factory and
executor modules should not be imported just to enumerate available plugins.

## Factory and runtime context

The descriptor keeps a required runtime target and may optionally declare a
factory target:

```python
from nanobot.channels import BaseChannel
from nanobot.channels.context import ChannelRuntimeContext
from nanobot.channels.plugin import ChannelPlugin


def create_channel(context: ChannelRuntimeContext) -> BaseChannel:
    return WebhookChannel(
        context.channel_config,
        context.bus,
        client=context.services.get("client"),
    )


PLUGIN = ChannelPlugin(
    name="webhook",
    display_name="Webhook",
    runtime="example_channels.webhook.runtime:WebhookChannel",
    factory="example_channels.webhook.factory:create_channel",
)
```

The factory is a `module:attribute` target. Nanobot calls it with a
`ChannelRuntimeContext` and expects a `BaseChannel` instance whose `name`
matches `ChannelPlugin.name`.

The context exposes:

- `config` — host configuration;
- `bus` — the host MessageBus;
- `channel_config` — configuration for this channel;
- `channel_name` and `runtime_name` — descriptor and runtime identity;
- `network` — host network configuration;
- `services` — host-injected service objects.

The embedding application supplies services through
`ChannelManager(..., runtime_services={...})`. The mapping is read-only from
the channel's perspective; service ownership and lifecycle remain with the
embedding host.

The `runtime` target remains required and must resolve to a `BaseChannel`
subclass whose `name` matches the descriptor. This lets CLI inspection and
`nanobot plugins list` work from the same lightweight descriptor. When
`factory` is omitted, Nanobot retains the direct runtime-class construction
path for compatibility.

## Scope

This contract covers channel discovery, descriptor loading, factory
construction and generic host-service injection. It does not define CA SKILL
resolution, Procedure execution, SBI semantics, Gateway lifecycle completion
or Owner invocation. Those belong to NanoCA's own architecture and later
implementation stages.
