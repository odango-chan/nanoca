"""Entry-point discovery and descriptor contract for the external fixture channel."""

from __future__ import annotations

import subprocess
import sys

from nanoca.adapters.upstream import (
    ChannelPlugin,
    discover_enabled,
    discover_plugins,
    load_channel_package,
    load_channel_plugin,
)
from nanoca.channels.fixture.factory import create_channel
from nanoca.channels.fixture.plugin import PLUGIN
from nanoca.channels.fixture.runtime import FixtureChannel

FIXTURE_NAME = "nanoca_fixture"
BUILTIN_NAMES = ("telegram", "discord", "slack", "email", "websocket")


def test_discover_plugins_merges_entry_point_and_builtin_descriptors() -> None:
    plugins = discover_plugins()

    assert FIXTURE_NAME in plugins, "nanoca channel entry point was not discovered"
    fixture = plugins[FIXTURE_NAME]
    assert isinstance(fixture, ChannelPlugin)
    assert fixture is PLUGIN
    assert fixture.name == FIXTURE_NAME
    assert fixture.display_name == "NanoCA Fixture Channel"
    assert fixture.runtime == "nanoca.channels.fixture.runtime:FixtureChannel"
    assert fixture.factory == "nanoca.channels.fixture.factory:create_channel"
    assert fixture.default_enabled is False
    assert fixture.management.multi_instance is False
    assert fixture.setup is not None
    assert set(fixture.setup.fields) == {"allowFrom"}
    assert fixture.setup.fields["allowFrom"].kind == "list"

    for name in BUILTIN_NAMES:
        assert name in plugins, f"built-in channel descriptor missing: {name}"
        builtin = plugins[name]
        assert builtin.name == name
        assert builtin.runtime.startswith(f"nanobot.channels.{name}.")
        # Built-in descriptors keep the unchanged class-based construction path.
        assert builtin.factory is None
    assert "_setup" not in plugins


def test_discover_plugins_enabled_names_filter_handles_external_entry_point() -> None:
    builtin_only = discover_plugins({"websocket"})
    assert set(builtin_only) == {"websocket"}
    assert FIXTURE_NAME not in builtin_only

    fixture_only = discover_plugins({FIXTURE_NAME})
    assert set(fixture_only) == {FIXTURE_NAME}
    assert fixture_only[FIXTURE_NAME].name == FIXTURE_NAME


def test_fixture_descriptor_resolves_runtime_and_factory_targets() -> None:
    plugin = load_channel_plugin(FIXTURE_NAME)
    assert plugin is PLUGIN
    assert plugin.load_channel_class() is FixtureChannel

    factory = plugin.load_channel_factory()
    assert factory is create_channel

    # The fixture is a genuine external package: it is not an in-tree
    # nanobot.channels.<name> package manifest.
    assert load_channel_package(FIXTURE_NAME) is None


def test_discover_enabled_loads_only_the_requested_fixture_runtime() -> None:
    loaded = discover_enabled({FIXTURE_NAME}, _plugins=discover_plugins({FIXTURE_NAME}))
    assert loaded == {FIXTURE_NAME: FixtureChannel}


def test_plugin_module_is_a_dependency_free_manifest() -> None:
    script = (
        "import sys\n"
        "from nanoca.channels.fixture.plugin import PLUGIN\n"
        "assert 'nanoca.channels.fixture.runtime' not in sys.modules\n"
        "assert 'nanoca.channels.fixture.factory' not in sys.modules\n"
        "assert 'nanoca.channels.fixture.config' not in sys.modules\n"
        "assert 'nanoca.adapters.executor' not in sys.modules\n"
        "assert PLUGIN.name == 'nanoca_fixture'\n"
        "assert PLUGIN.default_enabled is False\n"
        "print(PLUGIN.runtime)\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "nanoca.channels.fixture.runtime:FixtureChannel"
