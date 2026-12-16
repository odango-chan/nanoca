"""Tests for NanoCA's Stage A integration-path probe and local-shim POC.

These tests run in the NanoCA (post-patch) test environment: the patched
``nanobot-ai==0.5.0+nanoca.2`` wheel is installed and NanoCA is installed (or
importable from the repository root).  They assert the post-patch evidence:

* the probe reports the external channel extension points present,
* a temporary external channel entry point is discovered and auto-loaded,
* the shim proves public-API construction/lifecycle but is NOT sufficient for
  upstream discovery/loading.

Baseline (unpatched ``nanobot-ai==0.5.0``) expectations are encoded as pure
unit tests of the verdict derivation + documented in
``docs/integration-path-analysis.md`` with the captured baseline report; they do
not require an unpatched environment in this test suite.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import importlib.metadata as importlib_metadata
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from nanoca_stage_a import probe as probe_mod
from nanoca_stage_a import shim as shim_mod

REPO_ROOT = Path(__file__).resolve().parents[1]
PROBE_CHECKS = {
    "installed_nanobot_origin",
    "public_extension",
    "tools_entrypoint_precedent",
    "entrypoint_discovery_static",
    "discovery_consumers_static",
    "gateway_injection_hook",
    "entrypoint_discovery_dynamic",
    "di_factory_contract",
    "runtime_loading",
    "gateway_external_channel_path",
    "shim_constructor_injection",
    "shim_manager_lifecycle",
    "shim_discoverable_by_upstream",
}


def _checks_by_id(report: dict) -> dict[str, dict]:
    return {check["id"]: check for check in report["checks"]}


def _synthetic_checks(statuses: dict[str, str]) -> list[dict]:
    return [{"id": check_id, "status": status} for check_id, status in statuses.items()]


@pytest.fixture(scope="module")
def probe_report() -> dict:
    """Run the probe once for the post-patch test environment."""
    return probe_mod.run_probe(label="pytest")


# --------------------------------------------------------------------------- #
# Probe report structure / post-patch verdicts
# --------------------------------------------------------------------------- #


def test_probe_report_is_json_serializable_and_complete(probe_report: dict) -> None:
    assert probe_report["schema"] == probe_mod.PROBE_SCHEMA
    assert probe_report["schema_version"] == probe_mod.PROBE_SCHEMA_VERSION
    assert probe_report["probe"]["label"] == "pytest"
    assert isinstance(probe_report["probe"]["duration_seconds"], float)

    environment = probe_report["environment"]
    assert environment["nanobot"]["distribution_installed"] is True
    assert environment["nanobot"]["importable"] is True
    assert environment["nanobot"]["shadowed_by_source_checkout"] is False
    assert environment["nanobot"]["distribution_version"]

    check_ids = {check["id"] for check in probe_report["checks"]}
    assert PROBE_CHECKS <= check_ids
    for check in probe_report["checks"]:
        assert set(check) == {"id", "method", "status", "evidence", "notes"}
        assert check["status"] in {probe_mod.PASS, probe_mod.FAIL, probe_mod.UNKNOWN}
        assert isinstance(check["evidence"], dict)
        assert isinstance(check["notes"], str)

    verdict_ids = set(probe_report["verdicts"])
    assert verdict_ids == set(probe_mod._VERDICT_BASIS)
    assert set(probe_report["verdict_basis"]) == verdict_ids
    assert set(probe_report["verdict_notes"]) == verdict_ids
    assert all(isinstance(value, bool) for value in probe_report["verdicts"].values())

    # The report must survive a JSON round-trip unchanged.
    round_tripped = json.loads(json.dumps(probe_report))
    assert round_tripped == probe_report


def test_probe_postpatch_verdicts(probe_report: dict) -> None:
    environment = probe_report["environment"]
    version = environment["nanobot"]["distribution_version"]
    assert version.startswith("0.5.0"), version
    assert "+" in version, (
        "post-patch tests expect the pinned local build (e.g. 0.5.0+nanoca.2); "
        f"got {version!r}"
    )

    verdicts = probe_report["verdicts"]
    assert verdicts["PUBLIC_EXTENSION"] is True
    assert verdicts["EXTERNAL_CHANNEL_DISCOVERY"] is True
    assert verdicts["DI_CONTRACT"] is True
    assert verdicts["RUNTIME_LOADING"] is True
    assert verdicts["PATCH_PRESENT"] is True
    assert verdicts["PATCH_REQUIRED"] is False
    assert verdicts["SHIM_PARTIAL_CAPABILITY"] is True
    # The shim remains a partial capability: the patched upstream still has no
    # gateway injection hook, and a shim channel has no nanobot.channels entry point.
    assert verdicts["SHIM_SUFFICIENT"] is False
    # This is a locally patched wheel, not an unmodified upstream release.
    assert verdicts["ZERO_PATCH_POSSIBLE"] is False


def test_probe_postpatch_extension_checks(probe_report: dict) -> None:
    checks = _checks_by_id(probe_report)
    expected_pass = {
        "installed_nanobot_origin",
        "public_extension",
        "tools_entrypoint_precedent",
        "entrypoint_discovery_static",
        "discovery_consumers_static",
        "entrypoint_discovery_dynamic",
        "di_factory_contract",
        "runtime_loading",
        "gateway_external_channel_path",
        "shim_constructor_injection",
        "shim_manager_lifecycle",
    }
    for check_id in expected_pass:
        assert checks[check_id]["status"] == probe_mod.PASS, (
            check_id,
            checks[check_id]["status"],
            checks[check_id]["notes"],
            checks[check_id]["evidence"],
        )
    # Honest negative findings that remain true after the minimal patch:
    assert checks["gateway_injection_hook"]["status"] == probe_mod.FAIL
    assert checks["shim_discoverable_by_upstream"]["status"] == probe_mod.FAIL

    dynamic = checks["entrypoint_discovery_dynamic"]["evidence"]
    assert dynamic["external_entry_point_visible"] is True
    assert dynamic["external_discovered"] is True
    assert probe_mod.EXTERNAL_CHANNEL_NAME in dynamic["discover_plugins_names"]
    assert dynamic["external_runtime_class_valid"] is True
    assert dynamic["external_plugin_descriptor"]["factory"] == (
        f"{probe_mod.EXTERNAL_CHANNEL_NAME}.factory:create_channel"
    )

    di = checks["di_factory_contract"]["evidence"]
    assert di["required"] == {key: True for key in di["required"]}
    context_fields = di["channel_runtime_context"]["fields"]
    assert {"config", "bus", "channel_config", "channel_name", "runtime_name", "network", "services"} <= set(
        context_fields
    )
    assert di["dynamic_factory_resolution"]["callable"] is True

    runtime = checks["runtime_loading"]["evidence"]
    assert runtime["external_channel_auto_loaded"] is True
    assert runtime["factory_declared_in_entry_point_descriptor"] is True
    assert runtime["factory_context_delivered"] is True
    assert runtime["runtime_services_supported"] is True
    assert runtime["runtime_services_marker_delivered"] is True
    assert runtime["context_services"] == {
        probe_mod._RUNTIME_SERVICES_MARKER_KEY: probe_mod._RUNTIME_SERVICES_MARKER_VALUE
    }

    gateway = checks["gateway_external_channel_path"]["evidence"]
    assert gateway["full_gateway_process_started"] is False
    assert gateway["gateway_constructs_channel_manager"] is True
    assert gateway["manager_init_uses_discover_plugins"] is True
    assert gateway["external_entry_point_discovered"] is True
    assert gateway["external_channel_auto_loaded_from_config"] is True


def test_probe_cleans_up_temporary_external_distribution(probe_report: dict) -> None:
    """The fake external channel must not leak into the environment."""
    assert probe_report["environment"]["external_channel_simulation"]["name"] == probe_mod.EXTERNAL_CHANNEL_NAME
    entry_point_names = [
        entry_point.name
        for entry_point in importlib_metadata.entry_points(group=probe_mod.ENTRY_POINT_GROUP)
    ]
    assert probe_mod.EXTERNAL_CHANNEL_NAME not in entry_point_names
    from nanobot.channels.registry import discover_plugins

    assert probe_mod.EXTERNAL_CHANNEL_NAME not in discover_plugins()


def test_probe_discovers_installed_nanoca_fixture_entry_point(probe_report: dict) -> None:
    """When NanoCA is installed as a distribution, its real entry point is discovered."""
    try:
        importlib_metadata.version("nanoca-fixture")
    except importlib_metadata.PackageNotFoundError:
        pytest.skip("nanoca-fixture is not installed as a distribution in this environment")

    entry_point_names = [
        entry_point["name"]
        for entry_point in probe_report["environment"]["entry_points"][probe_mod.ENTRY_POINT_GROUP]
    ]
    assert "nanoca_fixture" in entry_point_names, entry_point_names

    from nanobot.channels.registry import discover_plugins

    plugins = discover_plugins()
    assert "nanoca_fixture" in plugins
    plugin = plugins["nanoca_fixture"]
    assert plugin.name == "nanoca_fixture"
    assert plugin.display_name == "NanoCA Fixture Channel"
    assert getattr(plugin, "factory", None) == "nanoca_fixture.factory:create_channel"
    channel_cls = plugin.load_channel_class()
    assert channel_cls.name == "nanoca_fixture"


# --------------------------------------------------------------------------- #
# Verdict derivation: baseline vs patched (pure unit test, environment-free)
# --------------------------------------------------------------------------- #


def test_verdict_derivation_baseline_and_patched() -> None:
    baseline_statuses = {
        "public_extension": "PASS",
        "entrypoint_discovery_static": "FAIL",
        "entrypoint_discovery_dynamic": "FAIL",
        "di_factory_contract": "FAIL",
        "runtime_loading": "FAIL",
        "shim_constructor_injection": "PASS",
        "shim_manager_lifecycle": "PASS",
        "shim_discoverable_by_upstream": "FAIL",
        "gateway_injection_hook": "FAIL",
    }
    baseline = probe_mod.compute_verdicts(
        _synthetic_checks(baseline_statuses),
        {"nanobot": {"distribution_version": "0.5.0"}},
    )
    assert baseline == {
        "PUBLIC_EXTENSION": True,
        "EXTERNAL_CHANNEL_DISCOVERY": False,
        "DI_CONTRACT": False,
        "RUNTIME_LOADING": False,
        "SHIM_PARTIAL_CAPABILITY": True,
        "SHIM_SUFFICIENT": False,
        "PATCH_PRESENT": False,
        "PATCH_REQUIRED": True,
        "ZERO_PATCH_POSSIBLE": False,
    }

    patched_statuses = {
        "public_extension": "PASS",
        "entrypoint_discovery_static": "PASS",
        "entrypoint_discovery_dynamic": "PASS",
        "di_factory_contract": "PASS",
        "runtime_loading": "PASS",
        "shim_constructor_injection": "PASS",
        "shim_manager_lifecycle": "PASS",
        "shim_discoverable_by_upstream": "FAIL",
        "gateway_injection_hook": "FAIL",
    }
    patched = probe_mod.compute_verdicts(
        _synthetic_checks(patched_statuses),
        {"nanobot": {"distribution_version": "0.5.0+nanoca.2"}},
    )
    assert patched == {
        "PUBLIC_EXTENSION": True,
        "EXTERNAL_CHANNEL_DISCOVERY": True,
        "DI_CONTRACT": True,
        "RUNTIME_LOADING": True,
        "SHIM_PARTIAL_CAPABILITY": True,
        "SHIM_SUFFICIENT": False,
        "PATCH_PRESENT": True,
        "PATCH_REQUIRED": False,
        "ZERO_PATCH_POSSIBLE": False,
    }

    # If a future unmodified upstream release shipped the extension points, the
    # probe would classify that as a zero-patch path.
    future_upstream = probe_mod.compute_verdicts(
        _synthetic_checks(patched_statuses),
        {"nanobot": {"distribution_version": "0.6.0"}},
    )
    assert future_upstream["PATCH_REQUIRED"] is False
    assert future_upstream["PATCH_PRESENT"] is True
    assert future_upstream["ZERO_PATCH_POSSIBLE"] is True

    # A shim-only world (shim discoverable + gateway hook) would make the shim
    # sufficient and remove the patch requirement.
    shim_only_statuses = dict(baseline_statuses)
    shim_only_statuses["shim_discoverable_by_upstream"] = "PASS"
    shim_only_statuses["gateway_injection_hook"] = "PASS"
    shim_only = probe_mod.compute_verdicts(
        _synthetic_checks(shim_only_statuses),
        {"nanobot": {"distribution_version": "0.5.0"}},
    )
    assert shim_only["SHIM_SUFFICIENT"] is True


# --------------------------------------------------------------------------- #
# Report writing + CLI contract
# --------------------------------------------------------------------------- #


def test_write_report_roundtrip(probe_report: dict, tmp_path: Path) -> None:
    target = tmp_path / "nested" / "report.json"
    written = probe_mod.write_report(probe_report, target)
    assert written == target
    assert target.is_file()
    loaded = json.loads(target.read_text(encoding="utf-8"))
    assert loaded == probe_report


def test_probe_cli_module_contract(tmp_path: Path) -> None:
    """The Stage A probe remains runnable as an engineering script from the repo root."""
    report_path = tmp_path / "probe-cli.json"
    env_tmp = tmp_path / "tmp"
    env_tmp.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["TMP"] = str(env_tmp)
    env["TEMP"] = str(env_tmp)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(REPO_ROOT), env.get("PYTHONPATH", "")]
    ).rstrip(os.pathsep)
    completed = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "tools" / "stage-a" / "nanoca_stage_a" / "probe.py"),
            "--label",
            "pytest-cli",
            "--expect",
            "patched",
            "--json",
            str(report_path),
            "--quiet",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=240,
        env=env,
    )
    assert completed.returncode == 0, (
        f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["probe"]["label"] == "pytest-cli"
    assert report["verdicts"]["RUNTIME_LOADING"] is True
    assert report["verdicts"]["PATCH_REQUIRED"] is False


def test_format_summary_mentions_verdicts(probe_report: dict) -> None:
    summary = probe_mod.format_summary(probe_report)
    assert "NanoCA integration-path probe" in summary
    assert "RUNTIME_LOADING: true" in summary
    assert "SHIM_SUFFICIENT: false" in summary


# --------------------------------------------------------------------------- #
# Local shim POC: public API only
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_shim_constructor_injection() -> None:
    from nanobot.bus.queue import MessageBus
    from nanobot.channels.base import BaseChannel

    executor = shim_mod.PassthroughShimExecutor()
    bus = MessageBus()
    channel = shim_mod.build_shim_channel(executor=executor, bus=bus)

    assert isinstance(channel, BaseChannel)
    assert channel.name == shim_mod.SHIM_CHANNEL_NAME
    assert channel.executor is executor
    assert isinstance(executor, shim_mod.ShimExecutor)

    returned = await asyncio.wait_for(channel.receive("user-1", "chat-1", "hello shim"), timeout=10)
    assert returned is True
    inbound = await asyncio.wait_for(bus.consume_inbound(), timeout=10)
    assert (inbound.channel, inbound.sender_id, inbound.chat_id, inbound.content) == (
        channel.name,
        "user-1",
        "chat-1",
        "hello shim",
    )
    assert len(executor.calls) == 1
    assert executor.calls[0] is channel.received[0]


@pytest.mark.asyncio
async def test_shim_manager_lifecycle(tmp_path: Path) -> None:
    from nanobot.bus.events import OutboundMessage
    from nanobot.bus.queue import MessageBus

    bus = MessageBus()
    manager = shim_mod.build_shim_manager(config_path=tmp_path / "config.json", bus=bus)
    assert manager.channels == {}

    executor = shim_mod.PassthroughShimExecutor()
    channel = shim_mod.build_shim_channel(executor=executor, bus=bus)
    shim_mod.register_channel(manager, channel)

    assert manager.get_channel(channel.name) is channel
    assert channel.name in manager.enabled_channels
    assert manager.get_status()[channel.name]["state"] == "stopped"

    start_task: asyncio.Task | None = asyncio.create_task(manager.start_all())
    try:
        started = await asyncio.wait_for(channel.wait_started(timeout=10), timeout=15)
        assert started is True
        assert channel.is_running is True
        # start() blocks until stop(), so start_all() stays pending while running.
        assert start_task.done() is False

        await bus.publish_outbound(
            OutboundMessage(channel=channel.name, chat_id="chat-1", content="shim outbound ping")
        )
        assert await asyncio.wait_for(channel.wait_for_sent(timeout=10), timeout=15) is True
        assert [message.content for message in channel.sent] == ["shim outbound ping"]

        await asyncio.wait_for(manager.stop_all(), timeout=15)
        await asyncio.wait_for(start_task, timeout=15)
        assert channel.is_running is False
        assert channel.start_count == 1
        assert channel.stop_count >= 1
        assert start_task.done() is True
    finally:
        if start_task is not None and not start_task.done():
            with contextlib.suppress(Exception):
                await asyncio.wait_for(manager.stop_all(), timeout=5)
            with contextlib.suppress(Exception):
                await asyncio.wait_for(start_task, timeout=5)
            if not start_task.done():
                start_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await start_task


@pytest.mark.asyncio
async def test_shim_receive_uses_injected_executor_reply() -> None:
    from nanobot.bus.queue import MessageBus

    class TransformExecutor:
        def __init__(self) -> None:
            self.calls: list[shim_mod.ShimEnvelope] = []

        async def execute(self, envelope: shim_mod.ShimEnvelope) -> shim_mod.ShimEnvelope:
            self.calls.append(envelope)
            return shim_mod.ShimEnvelope(
                sender_id=envelope.sender_id,
                chat_id=envelope.chat_id,
                content=f"echo:{envelope.content}",
                metadata={"handled_by": "injected-executor"},
            )

    executor = TransformExecutor()
    bus = MessageBus()
    channel = shim_mod.build_shim_channel(executor=executor, bus=bus)
    assert await asyncio.wait_for(channel.receive("u1", "c1", "ping"), timeout=10) is True
    inbound = await asyncio.wait_for(bus.consume_inbound(), timeout=10)
    assert inbound.content == "echo:ping"
    assert inbound.metadata.get("handled_by") == "injected-executor"
    assert len(executor.calls) == 1


def test_shim_not_discovered_or_autoloaded(tmp_path: Path) -> None:
    assert shim_mod.shim_channel_discovered() is False
    assert shim_mod.upstream_manager_autoloads(config_path=tmp_path / "config.json") is False

    entry_point_names = [
        entry_point.name
        for entry_point in importlib_metadata.entry_points(group=probe_mod.ENTRY_POINT_GROUP)
    ]
    assert shim_mod.SHIM_CHANNEL_NAME not in entry_point_names
    assert probe_mod.EXTERNAL_CHANNEL_NAME not in entry_point_names


def test_shim_uses_only_public_surface_without_monkeypatching() -> None:
    """Static guard: no monkeypatch, no fake nanobot paths, no private manager internals."""
    source = Path(shim_mod.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)

    allowed_nanobot_imports = {
        "nanobot.bus.events",
        "nanobot.bus.queue",
        "nanobot.channels.base",
        "nanobot.channels.manager",
        "nanobot.channels.registry",
        "nanobot.config.schema",
    }
    found_nanobot_imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "nanobot" or alias.name.startswith("nanobot."):
                    found_nanobot_imports.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module == "nanobot" or module.startswith("nanobot."):
                found_nanobot_imports.add(module)
    assert found_nanobot_imports, "shim should import the public nanobot API"
    assert found_nanobot_imports <= allowed_nanobot_imports, found_nanobot_imports - allowed_nanobot_imports

    # No dynamic module/attribute mutation or mocking machinery.
    for forbidden in ("sys.modules", "unittest.mock", "importlib.reload", "setattr(", "delattr("):
        assert forbidden not in source, forbidden

    # Registration mutates the public mapping only; no private manager internals.
    assert "manager.channels[" in source
    for private_name in (
        "_channel_owners",
        "_channel_runtime_specs",
        "_channel_errors",
        "_channel_tasks",
        "_init_channels",
        "_build_channel",
        "_start_channel",
        "_stop_channel",
        "discover_plugins =",
    ):
        assert private_name not in source, private_name
