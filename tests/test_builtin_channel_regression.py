"""Regression checks for built-in channels, repo hygiene and the patched API."""

from __future__ import annotations

import dataclasses
import importlib.metadata
import inspect
import subprocess
import sys
from pathlib import Path

import nanoca.adapters.upstream as upstream
from nanoca.adapters.upstream import (
    BaseChannel,
    ChannelPlugin,
    discover_enabled,
    discover_plugins,
    load_channel_package,
    load_channel_plugin,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILTIN_CHANNELS = ("telegram", "discord", "slack", "email", "websocket")


def test_builtin_descriptors_still_present_and_unchanged() -> None:
    plugins = discover_plugins()
    assert "_setup" not in plugins
    for name in BUILTIN_CHANNELS:
        assert name in plugins, f"built-in channel descriptor missing: {name}"
        plugin = plugins[name]
        assert isinstance(plugin, ChannelPlugin)
        assert plugin.name == name
        assert plugin.runtime.startswith(f"nanobot.channels.{name}.")
        # Built-ins keep the pre-patch class constructor path (no factory).
        assert plugin.factory is None
        package_plugin = load_channel_package(name)
        assert package_plugin is not None
        assert package_plugin.name == name
        assert package_plugin.runtime == plugin.runtime
    assert plugins["websocket"].default_enabled is True


def test_builtin_runtimes_load_via_public_descriptor_api() -> None:
    websocket = load_channel_plugin("websocket")
    assert websocket.default_enabled is True
    websocket_cls = websocket.load_channel_class()
    assert issubclass(websocket_cls, BaseChannel)
    assert websocket_cls is not BaseChannel
    assert websocket_cls.name == "websocket"

    email = load_channel_plugin("email")
    email_cls = email.load_channel_class()
    assert issubclass(email_cls, BaseChannel)
    assert email_cls.name == "email"

    loaded = discover_enabled({"websocket", "email"})
    assert loaded == {"websocket": websocket_cls, "email": email_cls}


def test_no_vendored_upstream_source_or_package_in_repository() -> None:
    assert not (REPO_ROOT / "nanobot").exists(), (
        "vendored upstream nanobot/ package must not exist in the repository"
    )
    assert not (REPO_ROOT / "vendor" / "nanobot").exists()
    assert not (REPO_ROOT / "nanoca" / "nanobot").exists()

    import nanobot

    nanobot_path = Path(nanobot.__file__).resolve()
    assert REPO_ROOT not in nanobot_path.parents, (
        "nanobot must be imported from the installed distribution, not the repo: "
        f"{nanobot_path}"
    )


def test_license_and_third_party_notices_retained() -> None:
    license_file = REPO_ROOT / "LICENSE"
    notices_file = REPO_ROOT / "THIRD_PARTY_NOTICES.md"
    assert license_file.is_file(), "LICENSE is missing"
    assert notices_file.is_file(), "THIRD_PARTY_NOTICES.md is missing"

    license_text = license_file.read_text(encoding="utf-8")
    notices_text = notices_file.read_text(encoding="utf-8")
    assert "MIT License" in license_text
    assert "nanobot contributors" in license_text
    assert "Third-Party Notices" in notices_text
    assert "nanobot" in notices_text.lower()


def test_installed_nanobot_is_the_pinned_patched_distribution() -> None:
    assert importlib.metadata.version("nanobot-ai") == "0.5.0+nanoca.1"


def test_patched_generic_extension_api_surface_is_present() -> None:
    from nanobot.channels import ChannelRuntimeContext
    from nanobot.channels.context import ChannelRuntimeContext as ContextFromModule
    from nanobot.channels.manager import ChannelManager
    from nanobot.channels.plugin import ChannelPlugin as UpstreamChannelPlugin

    assert ChannelRuntimeContext is ContextFromModule
    context_fields = {field.name for field in dataclasses.fields(ChannelRuntimeContext)}
    assert {
        "config",
        "bus",
        "channel_config",
        "channel_name",
        "runtime_name",
        "network",
        "services",
    } <= context_fields

    assert "factory" in UpstreamChannelPlugin.__dataclass_fields__
    assert callable(getattr(UpstreamChannelPlugin, "load_channel_factory", None))

    parameters = inspect.signature(ChannelManager.__init__).parameters
    assert "runtime_services" in parameters
    assert parameters["runtime_services"].default is None
    assert "config_path" in parameters


def test_upstream_shim_reexports_public_apis_without_mutating_upstream() -> None:
    import nanobot.bus.queue as queue_module
    import nanobot.channels as channels_package
    import nanobot.channels.base as base_module
    import nanobot.channels.manager as manager_module
    import nanobot.channels.plugin as plugin_module
    import nanobot.channels.registry as registry_module
    import nanobot.config.schema as schema_module

    assert upstream.ChannelManager is manager_module.ChannelManager
    assert upstream.ChannelRuntimeContext is channels_package.ChannelRuntimeContext
    assert upstream.ChannelPlugin is plugin_module.ChannelPlugin
    assert upstream.BaseChannel is base_module.BaseChannel
    assert upstream.MessageBus is queue_module.MessageBus
    assert upstream.Config is schema_module.Config
    assert upstream.discover_plugins is registry_module.discover_plugins


def test_importing_upstream_shim_does_not_monkeypatch_nanobot() -> None:
    script = (
        "import nanobot.channels.manager as manager\n"
        "import nanobot.channels.plugin as plugin\n"
        "import nanobot.channels.registry as registry\n"
        "before = (\n"
        "    manager.ChannelManager,\n"
        "    plugin.ChannelPlugin,\n"
        "    registry.discover_plugins,\n"
        "    registry.discover_enabled,\n"
        ")\n"
        "import nanoca.adapters.upstream as shim\n"
        "after = (\n"
        "    manager.ChannelManager,\n"
        "    plugin.ChannelPlugin,\n"
        "    registry.discover_plugins,\n"
        "    registry.discover_enabled,\n"
        ")\n"
        "assert all(left is right for left, right in zip(before, after))\n"
        "assert shim.ChannelManager is manager.ChannelManager\n"
        "assert shim.ChannelPlugin is plugin.ChannelPlugin\n"
        "assert shim.discover_plugins is registry.discover_plugins\n"
        "print('ok')\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "ok"
