"""NanoCA Stage A integration-path capability probe.

The probe produces *mechanical, reproducible evidence* for the integration-path
decision recorded in the architecture contract:

* what the installed ``nanobot-ai`` distribution exposes publicly,
* whether an external channel entry point is actually discovered,
* whether a generic factory / runtime-context / runtime-services contract exists,
* whether a fresh ``ChannelManager`` (the object the upstream gateway builds)
  auto-loads an external channel from config,
* what a local shim can and cannot do, and
* whether an upstream patch is required for the installed distribution.

It uses only the standard library and the installed ``nanobot`` distribution.
NanoCA package metadata (version / source location) is optional.  It never
imports the pinned upstream source checkout; every static check reads the
*source of the installed distribution*.

Runnable as::

    python tools/stage-a/nanoca_stage_a/probe.py --json report.json

Programmatic API (used by ``nanoca_stage_a.cli`` and tests)::

    report = run_probe(label="baseline")
    write_report(report, Path("report.json"))

Checks are honest about their limits: a check is ``PASS`` only when the
capability was actually located/exercised, ``FAIL`` when the capability is
absent, and ``UNKNOWN`` when the probe could not establish a result (for
example, a missing dependency).  A missing/unpatched API never crashes the
probe.

Status values: ``PASS`` / ``FAIL`` / ``UNKNOWN`` (``NOT_RUN`` is used only in
the analysis document for verification-matrix items outside this probe).
"""

from __future__ import annotations

import argparse
import ast
import asyncio
import dataclasses
import importlib
import importlib.metadata as importlib_metadata
import inspect
import json
import os
import platform
import re
import shutil
import sys
import tempfile
import textwrap
import time
import traceback
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

_STAGE_A_ROOT = Path(__file__).resolve().parent.parent
if str(_STAGE_A_ROOT) not in sys.path:
    sys.path.insert(0, str(_STAGE_A_ROOT))

PROBE_SCHEMA = "nanoca.integration_probe/v1"
PROBE_SCHEMA_VERSION = 1

DISTRIBUTION_NAME = "nanobot-ai"
NANOCA_DISTRIBUTION_NAME = "nanoca"
ENTRY_POINT_GROUP = "nanobot.channels"
TOOLS_ENTRY_POINT_GROUP = "nanobot.tools"

EXTERNAL_CHANNEL_NAME = "nanoca_probe_ext"
EXTERNAL_CHANNEL_DISPLAY_NAME = "NanoCA Probe External Channel"
EXTERNAL_DIST_NAME = "nanoca-probe-ext"
EXTERNAL_DIST_VERSION = "0.0.1"

PASS = "PASS"
FAIL = "FAIL"
UNKNOWN = "UNKNOWN"

_RUNTIME_SERVICES_MARKER_KEY = "probe_marker"
_RUNTIME_SERVICES_MARKER_VALUE = "nanoca-probe-runtime-services"

_VERDICT_BASIS: dict[str, list[str]] = {
    "PUBLIC_EXTENSION": ["public_extension"],
    "EXTERNAL_CHANNEL_DISCOVERY": ["entrypoint_discovery_static", "entrypoint_discovery_dynamic"],
    "DI_CONTRACT": ["di_factory_contract"],
    "RUNTIME_LOADING": ["runtime_loading"],
    "SHIM_PARTIAL_CAPABILITY": ["shim_constructor_injection", "shim_manager_lifecycle"],
    "SHIM_SUFFICIENT": [
        "shim_constructor_injection",
        "shim_manager_lifecycle",
        "shim_discoverable_by_upstream",
        "gateway_injection_hook",
    ],
    "PATCH_PRESENT": [
        "entrypoint_discovery_static",
        "entrypoint_discovery_dynamic",
        "di_factory_contract",
    ],
    "PATCH_REQUIRED": ["public_extension", "runtime_loading"],
    "ZERO_PATCH_POSSIBLE": [
        "public_extension",
        "entrypoint_discovery_static",
        "entrypoint_discovery_dynamic",
        "di_factory_contract",
        "runtime_loading",
    ],
}

_VERDICT_NOTES: dict[str, str] = {
    "PUBLIC_EXTENSION": (
        "BaseChannel, ChannelPlugin and ChannelManager are importable from the installed nanobot distribution."
    ),
    "EXTERNAL_CHANNEL_DISCOVERY": (
        "Installed registry source uses entry points in group 'nanobot.channels' AND a temporary external "
        "channel plugin with a real dist-info entry point is returned by discover_plugins()."
    ),
    "DI_CONTRACT": (
        "ChannelPlugin exposes a 'factory' field + load_channel_factory(), ChannelRuntimeContext is exported "
        "from nanobot.channels with a 'services' field, ChannelManager.__init__ accepts runtime_services, "
        "and the factory target resolves to a callable."
    ),
    "RUNTIME_LOADING": (
        "A fresh ChannelManager with the external channel enabled in config auto-constructs that channel "
        "from the entry point (and delivers runtime_services through the factory context when supported)."
    ),
    "SHIM_PARTIAL_CAPABILITY": (
        "A public-API shim can construct a BaseChannel subclass with a constructor-injected executor and "
        "delegate lifecycle/dispatch to ChannelManager after registering into manager.channels."
    ),
    "SHIM_SUFFICIENT": (
        "Shim partial capability AND the shim channel is discoverable/auto-loaded by upstream AND the upstream "
        "gateway exposes a channel injection hook. All conditions must hold."
    ),
    "PATCH_PRESENT": (
        "The installed distribution exposes both external entry-point discovery and the DI/factory contract."
    ),
    "PATCH_REQUIRED": (
        "The public channel classes exist but runtime loading of an external channel does not work with the "
        "installed distribution; an upstream patch is required for this environment."
    ),
    "ZERO_PATCH_POSSIBLE": (
        "Extension points are present, external runtime loading works, and the installed distribution version "
        "has no local (+...) segment, i.e. an unmodified upstream release already provides them. False on the "
        "unpatched baseline and false on our locally patched wheel; it documents how a future zero-patch path "
        "would be proven."
    ),
}


# --------------------------------------------------------------------------- #
# Small JSON / path helpers
# --------------------------------------------------------------------------- #


def _jsonable(value: Any) -> Any:
    """Convert an evidence value into JSON-serializable primitives."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_jsonable(item) for item in value]
    try:
        return repr(value)
    except Exception:  # pragma: no cover - defensive
        return f"<unrepr {type(value).__name__}>"


def _make_check(
    check_id: str,
    method: str,
    status: str,
    evidence: dict[str, Any] | None = None,
    notes: str = "",
) -> dict[str, Any]:
    return {
        "id": check_id,
        "method": method,
        "status": status,
        "evidence": _jsonable(evidence or {}),
        "notes": notes,
    }


def _error_evidence(exc: BaseException) -> dict[str, Any]:
    return {
        "error": f"{type(exc).__name__}: {exc}",
        "traceback": traceback.format_exc(limit=12),
    }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _nanobot_package_dir() -> Path | None:
    try:
        import nanobot

        file_name = getattr(nanobot, "__file__", None)
        return Path(file_name).resolve().parent if file_name else None
    except Exception:
        return None


def _entry_points(group: str) -> list[dict[str, Any]]:
    """List entry points installed in *group* with distribution provenance."""
    try:
        eps = importlib_metadata.entry_points(group=group)
    except TypeError:  # pragma: no cover - Python < 3.10 fallback
        eps = importlib_metadata.entry_points().get(group, [])
    except Exception:
        return []
    result: list[dict[str, Any]] = []
    for ep in eps:
        dist = getattr(ep, "dist", None)
        result.append(
            {
                "name": ep.name,
                "value": ep.value,
                "distribution": getattr(dist, "name", None),
                "distribution_version": getattr(dist, "version", None),
            }
        )
    return sorted(result, key=lambda item: (item["name"], item["value"]))


def _nanoca_metadata() -> dict[str, Any]:
    info: dict[str, Any] = {
        "importable": False,
        "package_version": None,
        "module_file": None,
        "distribution_version": None,
    }
    try:
        import nanoca

        info["importable"] = True
        info["package_version"] = getattr(nanoca, "__version__", None)
        module_file = getattr(nanoca, "__file__", None)
        info["module_file"] = str(Path(module_file).resolve()) if module_file else None
    except Exception as exc:
        info["import_error"] = f"{type(exc).__name__}: {exc}"
    try:
        info["distribution_version"] = importlib_metadata.version(NANOCA_DISTRIBUTION_NAME)
    except importlib_metadata.PackageNotFoundError:
        pass
    except Exception as exc:  # pragma: no cover - defensive
        info["distribution_error"] = f"{type(exc).__name__}: {exc}"
    return info


def _collect_environment(*, label: str | None, timeout: float, keep_temp: bool) -> dict[str, Any]:
    """Describe the interpreter, platform and installed nanobot/NanoCA distributions."""
    nanobot_info: dict[str, Any] = {
        "distribution": DISTRIBUTION_NAME,
        "distribution_installed": False,
        "distribution_version": None,
        "distribution_location": None,
        "distribution_editable": False,
        "importable": False,
        "import_file": None,
        "module_version": None,
        "import_origin_in_distribution": None,
        "shadowed_by_source_checkout": None,
    }
    dist_location: Path | None = None
    try:
        dist = importlib_metadata.distribution(DISTRIBUTION_NAME)
        nanobot_info["distribution_installed"] = True
        nanobot_info["distribution_version"] = dist.version
        dist_location = Path(dist.locate_file("")).resolve()
        nanobot_info["distribution_location"] = str(dist_location)
        raw_direct_url = None
        with suppress(Exception):
            raw_direct_url = dist.read_text("direct_url.json")
        if raw_direct_url:
            with suppress(Exception):
                direct_url = json.loads(raw_direct_url)
                nanobot_info["distribution_editable"] = bool(direct_url.get("dir_info", {}).get("editable"))
    except importlib_metadata.PackageNotFoundError:
        pass
    except Exception as exc:  # pragma: no cover - defensive
        nanobot_info["distribution_error"] = f"{type(exc).__name__}: {exc}"

    try:
        import nanobot

        nanobot_info["importable"] = True
        module_file = getattr(nanobot, "__file__", None)
        nanobot_info["import_file"] = str(Path(module_file).resolve()) if module_file else None
        nanobot_info["module_version"] = getattr(nanobot, "__version__", None)
        if nanobot_info["import_file"] and dist_location is not None:
            try:
                inside = Path(nanobot_info["import_file"]).resolve().is_relative_to(dist_location)
            except Exception:  # pragma: no cover - path edge cases
                inside = str(nanobot_info["import_file"]).lower().startswith(str(dist_location).lower())
            nanobot_info["import_origin_in_distribution"] = bool(inside)
            editable = bool(nanobot_info["distribution_editable"])
            nanobot_info["shadowed_by_source_checkout"] = bool(
                not inside and not editable and nanobot_info["import_file"]
            )
    except Exception as exc:
        nanobot_info["import_error"] = f"{type(exc).__name__}: {exc}"

    env_keys = (
        "HOME",
        "USERPROFILE",
        "TMP",
        "TEMP",
        "NANOBOT_HOME",
        "NANOBOT_CONFIG",
        "UV_CACHE_DIR",
        "PYTHONPATH",
        "VIRTUAL_ENV",
    )
    relevant_env = {key: os.environ[key] for key in env_keys if key in os.environ}

    return {
        "probe": {
            "schema": PROBE_SCHEMA,
            "schema_version": PROBE_SCHEMA_VERSION,
            "generated_at": _utc_now(),
            "label": label,
            "cwd": str(Path.cwd()),
            "argv": list(sys.argv),
            "probe_file": str(Path(__file__).resolve()),
            "timeout_seconds": timeout,
            "keep_temp": keep_temp,
        },
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "executable": sys.executable,
            "sys_version": sys.version,
        },
        "platform": {
            "platform": platform.platform(),
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
        },
        "nanobot": nanobot_info,
        "nanoca": _nanoca_metadata(),
        "entry_points": {
            ENTRY_POINT_GROUP: _entry_points(ENTRY_POINT_GROUP),
            TOOLS_ENTRY_POINT_GROUP: _entry_points(TOOLS_ENTRY_POINT_GROUP),
        },
        "env": relevant_env,
        "sys_path": list(sys.path),
    }


# --------------------------------------------------------------------------- #
# Temporary external channel distribution (entry-point simulation)
# --------------------------------------------------------------------------- #


def _external_plugin_sources(name: str) -> dict[str, str]:
    """Return the source files of a temporary, probe-only external channel package.

    The package deliberately mirrors how a real out-of-tree channel distribution
    would be packaged: an importable package plus a ``dist-info`` directory with a
    ``nanobot.channels`` entry point whose name equals ``ChannelPlugin.name``.
    It is created in a temporary directory and prepended to ``sys.path``; nothing
    is installed into the environment.
    """
    runtime_module = f"{name}.runtime:ProbeExternalChannel"
    factory_module = f"{name}.factory:create_channel"
    plugin_source = textwrap.dedent(
        f'''\
        """Probe-only external channel descriptor (temporary, not part of NanoCA)."""
        from __future__ import annotations

        from dataclasses import fields

        from nanobot.channels.plugin import ChannelPlugin

        _KWARGS = {{
            "name": "{name}",
            "display_name": "{EXTERNAL_CHANNEL_DISPLAY_NAME}",
            "runtime": "{runtime_module}",
        }}
        # Only declare a factory when the installed ChannelPlugin actually accepts one.
        if any(field.name == "factory" for field in fields(ChannelPlugin)):
            _KWARGS["factory"] = "{factory_module}"

        PLUGIN = ChannelPlugin(**_KWARGS)
        '''
    )
    runtime_source = textwrap.dedent(
        f'''\
        """Probe-only external channel runtime (temporary, not part of NanoCA)."""
        from __future__ import annotations

        from typing import Any

        from nanobot.channels.base import BaseChannel


        class ProbeExternalChannel(BaseChannel):
            name = "{name}"
            display_name = "{EXTERNAL_CHANNEL_DISPLAY_NAME}"

            def __init__(self, config: Any, bus: Any, *, context: Any = None, **kwargs: Any) -> None:
                super().__init__(config, bus, **kwargs)
                self.context = context
                self.sent: list[Any] = []

            async def start(self) -> None:
                self._running = True

            async def stop(self) -> None:
                self._running = False

            async def send(self, msg: Any) -> None:
                self.sent.append(msg)
        '''
    )
    factory_source = textwrap.dedent(
        f'''\
        """Probe-only external channel factory (temporary, not part of NanoCA)."""
        from __future__ import annotations

        from typing import Any


        def create_channel(context: Any) -> Any:
            from {name}.runtime import ProbeExternalChannel

            return ProbeExternalChannel(context.channel_config, context.bus, context=context)
        '''
    )
    return {
        f"{name}/__init__.py": '"""Temporary probe-only external channel package (not part of NanoCA)."""\n',
        f"{name}/plugin.py": plugin_source,
        f"{name}/runtime.py": runtime_source,
        f"{name}/factory.py": factory_source,
    }


@contextmanager
def external_channel_plugin_env(
    *,
    name: str = EXTERNAL_CHANNEL_NAME,
    keep_temp: bool = False,
) -> Iterator[dict[str, Any]]:
    """Expose a temporary fake external channel distribution via ``sys.path``.

    Creates an importable package plus ``<dist>-<version>.dist-info`` with a
    ``[nanobot.channels]`` entry point, prepends the temporary root to
    ``sys.path`` and invalidates import caches before yielding.  On exit it
    removes the path, unloads the fake modules and deletes the temp directory
    (unless *keep_temp*).

    This exercises the real ``importlib.metadata`` -> registry path; it does not
    monkeypatch the registry or install anything.
    """
    root = Path(tempfile.mkdtemp(prefix="nanoca-probe-ext-"))
    sources = _external_plugin_sources(name)
    for relative_path, content in sources.items():
        target = root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    dist_info = root / f"{name}-{EXTERNAL_DIST_VERSION}.dist-info"
    dist_info.mkdir(parents=True, exist_ok=True)
    metadata = (
        "Metadata-Version: 2.1\n"
        f"Name: {EXTERNAL_DIST_NAME}\n"
        f"Version: {EXTERNAL_DIST_VERSION}\n"
        "Summary: Probe-only external Nanobot channel distribution (temporary)\n"
    )
    entry_points_txt = f"[{ENTRY_POINT_GROUP}]\n{name} = {name}.plugin:PLUGIN\n"
    (dist_info / "METADATA").write_text(metadata, encoding="utf-8")
    (dist_info / "entry_points.txt").write_text(entry_points_txt, encoding="utf-8")

    info: dict[str, Any] = {
        "root": str(root),
        "name": name,
        "dist_info": str(dist_info),
        "distribution_name": EXTERNAL_DIST_NAME,
        "distribution_version": EXTERNAL_DIST_VERSION,
        "entry_point_group": ENTRY_POINT_GROUP,
        "entry_point": f"{name} = {name}.plugin:PLUGIN",
        "generated_files": sources,
        "entry_points_txt": entry_points_txt,
    }

    sys.path.insert(0, str(root))
    importlib.invalidate_caches()
    try:
        yield info
    finally:
        with suppress(ValueError):
            sys.path.remove(str(root))
        for module_name in [
            loaded
            for loaded in list(sys.modules)
            if loaded == name or loaded.startswith(name + ".")
        ]:
            sys.modules.pop(module_name, None)
        importlib.invalidate_caches()
        if not keep_temp:
            shutil.rmtree(root, ignore_errors=True)


# --------------------------------------------------------------------------- #
# Static source helpers
# --------------------------------------------------------------------------- #


def _read_installed_source(nanobot_dir: Path | None, relative_path: str) -> tuple[Path | None, str | None]:
    if nanobot_dir is None:
        return None, None
    path = nanobot_dir / relative_path
    try:
        return path, path.read_text(encoding="utf-8")
    except OSError:
        return path, None


def _line_hits(source: str, pattern: str) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for line_number, line in enumerate(source.splitlines(), 1):
        if re.search(pattern, line):
            hits.append({"line": line_number, "text": line.strip()})
    return hits


def _ast_call_sites(source: str, targets: set[str]) -> list[dict[str, Any]]:
    """Find calls to any of *targets* with the enclosing function stack."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    sites: list[dict[str, Any]] = []
    stack: list[str] = []

    class _Visitor(ast.NodeVisitor):
        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:  # noqa: N802
            stack.append(node.name)
            self.generic_visit(node)
            stack.pop()

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:  # noqa: N802
            stack.append(node.name)
            self.generic_visit(node)
            stack.pop()

        def visit_ClassDef(self, node: ast.ClassDef) -> None:  # noqa: N802
            stack.append(node.name)
            self.generic_visit(node)
            stack.pop()

        def visit_Call(self, node: ast.Call) -> None:  # noqa: N802
            name: str | None = None
            if isinstance(node.func, ast.Name):
                name = node.func.id
            elif isinstance(node.func, ast.Attribute):
                name = node.func.attr
            if name in targets:
                sites.append(
                    {
                        "line": node.lineno,
                        "call": name,
                        "function": ".".join(stack) or "<module>",
                    }
                )
            self.generic_visit(node)

    _Visitor().visit(tree)
    return sites


# --------------------------------------------------------------------------- #
# Checks
# --------------------------------------------------------------------------- #


def _check_installed_nanobot_origin(nanobot_info: dict[str, Any]) -> tuple[str, dict[str, Any], str]:
    evidence = dict(nanobot_info)
    if not nanobot_info.get("distribution_installed"):
        return FAIL, evidence, f"{DISTRIBUTION_NAME} distribution is not installed in this interpreter."
    if not nanobot_info.get("importable"):
        return FAIL, evidence, "The nanobot package could not be imported."
    shadowed = nanobot_info.get("shadowed_by_source_checkout")
    if shadowed:
        return (
            FAIL,
            evidence,
            "nanobot was imported from outside the installed distribution (a source checkout shadows "
            "site-packages); dynamic checks would describe that source, not the installed wheel.",
        )
    if nanobot_info.get("import_origin_in_distribution") is False:
        return (
            UNKNOWN,
            evidence,
            "Import origin is not under the distribution location but the distribution is editable; "
            "treat dynamic checks as describing the editable source.",
        )
    return (
        PASS,
        evidence,
        "Imported nanobot originates from the installed distribution; dynamic checks describe the installed wheel.",
    )


def _check_public_extension() -> tuple[str, dict[str, Any], str]:
    evidence: dict[str, Any] = {}
    classes: dict[str, Any] = {}
    required: dict[str, bool] = {}

    from nanobot.channels import base as base_module
    from nanobot.channels import manager as manager_module
    from nanobot.channels import plugin as plugin_module

    try:
        import nanobot.channels as channels_package

        evidence["channels_package_all"] = list(getattr(channels_package, "__all__", []))
        evidence["channels_package_file"] = str(Path(channels_package.__file__).resolve())
    except Exception as exc:
        evidence["channels_package_error"] = f"{type(exc).__name__}: {exc}"

    imports = {
        "BaseChannel": (base_module, "BaseChannel"),
        "ChannelManager": (manager_module, "ChannelManager"),
        "ChannelPlugin": (plugin_module, "ChannelPlugin"),
    }
    for label, (module, attribute) in imports.items():
        try:
            obj = getattr(module, attribute)
            source_file = None
            source_line = None
            try:
                source_file = inspect.getsourcefile(obj)
                _source_lines, source_line = inspect.getsourcelines(obj)
            except Exception:
                pass
            classes[label] = {
                "imported": True,
                "module": getattr(obj, "__module__", module.__name__),
                "qualname": getattr(obj, "__qualname__", attribute),
                "source_file": source_file,
                "source_line": source_line,
            }
            required[label] = True
        except Exception as exc:
            classes[label] = {"imported": False, "error": f"{type(exc).__name__}: {exc}"}
            required[label] = False

    evidence["classes"] = classes
    try:
        from nanobot.channels.plugin import ChannelPlugin as _Plugin

        fields = [field.name for field in dataclasses.fields(_Plugin)] if dataclasses.is_dataclass(_Plugin) else []
        evidence["channel_plugin_fields"] = fields
        evidence["channel_plugin_is_dataclass"] = bool(dataclasses.is_dataclass(_Plugin))
    except Exception as exc:
        evidence["channel_plugin_fields_error"] = f"{type(exc).__name__}: {exc}"
    try:
        from nanobot.channels.manager import ChannelManager as _Manager

        signature = inspect.signature(_Manager.__init__)
        evidence["channel_manager_init_parameters"] = list(signature.parameters)
        evidence["channel_manager_init_has_runtime_services"] = "runtime_services" in signature.parameters
        try:
            evidence["channel_manager_init_source_file"] = inspect.getsourcefile(_Manager.__init__)
            evidence["channel_manager_init_source_line"] = inspect.getsourcelines(_Manager.__init__)[1]
        except Exception:
            pass
    except Exception as exc:
        evidence["channel_manager_init_error"] = f"{type(exc).__name__}: {exc}"

    try:
        from nanobot.channels import registry as registry_module

        evidence["discover_plugins_def_line"] = inspect.getsourcelines(registry_module.discover_plugins)[1]
        evidence["registry_file"] = str(Path(registry_module.__file__).resolve())
    except Exception:
        pass

    missing = [label for label, ok in required.items() if not ok]
    if missing:
        return FAIL, evidence, "Public classes not importable: " + ", ".join(missing)
    return (
        PASS,
        evidence,
        "BaseChannel, ChannelPlugin and ChannelManager are importable public names; this alone does not "
        "provide external discovery, DI or runtime loading (see later checks).",
    )


def _check_tools_entrypoint_precedent(nanobot_dir: Path | None) -> tuple[str, dict[str, Any], str]:
    path, source = _read_installed_source(nanobot_dir, "agent/tools/loader.py")
    if source is None:
        return UNKNOWN, {"file": str(path) if path else None}, "Installed nanobot/agent/tools/loader.py could not be read."
    entry_hits = _line_hits(source, r"\bentry_points\b")
    group_hits = _line_hits(source, r"""["']nanobot\.tools["']""")
    evidence = {
        "file": str(path),
        "entry_points_lines": entry_hits,
        "nanobot_tools_group_lines": group_hits,
    }
    if entry_hits and group_hits:
        return (
            PASS,
            evidence,
            "Upstream already discovers tool plugins through entry points (group 'nanobot.tools'); the "
            "channel registry has no equivalent mechanism on the unpatched distribution.",
        )
    return FAIL, evidence, "Expected entry_points(group='nanobot.tools') usage was not found in the installed tools loader."


def _check_entrypoint_discovery_static(nanobot_dir: Path | None) -> tuple[str, dict[str, Any], str]:
    path, source = _read_installed_source(nanobot_dir, "channels/registry.py")
    if source is None:
        return UNKNOWN, {"file": str(path) if path else None}, "Installed nanobot/channels/registry.py could not be read."
    entry_hits = _line_hits(source, r"\bentry_points\b")
    group_hits = _line_hits(source, r"""["']nanobot\.channels["']""")
    pkgutil_hits = _line_hits(source, r"\bpkgutil\b")
    package_scan_hits = _line_hits(source, r"_channel_package_names|has_channel_package")
    evidence = {
        "file": str(path),
        "entry_points_identifier_lines": entry_hits,
        "nanobot_channels_group_literal_lines": group_hits,
        "pkgutil_scan_lines": pkgutil_hits,
        "builtin_package_scan_lines": package_scan_hits,
        "entry_points_used": bool(entry_hits),
        "nanobot_channels_group_literal_present": bool(group_hits),
    }
    try:
        from nanobot.channels import registry as registry_module

        evidence["discover_plugins_def_line"] = inspect.getsourcelines(registry_module.discover_plugins)[1]
    except Exception:
        pass
    if entry_hits and group_hits:
        return (
            PASS,
            evidence,
            "Installed registry source references entry points with the 'nanobot.channels' group.",
        )
    return (
        FAIL,
        evidence,
        "Installed registry source has no entry_points usage for the 'nanobot.channels' group; it only scans "
        "built-in packages under nanobot/channels (pkgutil + manifest.py).",
    )


def _check_discovery_consumers_static(nanobot_dir: Path | None) -> tuple[str, dict[str, Any], str]:
    targets = {"discover_plugins", "discover_all", "discover_enabled"}
    locations = {
        "manager": "channels/manager.py",
        "cli_commands": "cli/commands.py",
        "cli_onboard": "cli/onboard.py",
        "optional_features": "optional_features.py",
        "gateway_runtime": "cli/gateway_runtime.py",
    }
    sites: dict[str, Any] = {}
    files: dict[str, str | None] = {}
    for label, relative_path in locations.items():
        path, source = _read_installed_source(nanobot_dir, relative_path)
        files[label] = str(path) if path else None
        sites[label] = _ast_call_sites(source, targets) if source else []
    manager_init_uses = any(
        site["call"] == "discover_plugins" and "_init_channels" in site["function"]
        for site in sites["manager"]
    )
    cli_plugins_list = any(
        site["call"] == "discover_plugins" and "plugins_list" in site["function"]
        for site in sites["cli_commands"]
    )
    cli_channels_status = any(
        site["call"] == "discover_all" and "channels_status" in site["function"]
        for site in sites["cli_commands"]
    )
    evidence = {
        "files": files,
        "call_sites": sites,
        "manager_init_uses_discover_plugins": manager_init_uses,
        "cli_plugins_list_uses_discover_plugins": cli_plugins_list,
        "cli_channels_status_uses_discover_all": cli_channels_status,
    }
    if manager_init_uses and cli_plugins_list and cli_channels_status:
        return (
            PASS,
            evidence,
            "Channel discovery surfaces consume the registry: ChannelManager._init_channels, `nanobot plugins "
            "list`, `nanobot channels status`, onboarding and optional-feature checks. A channel absent from "
            "the registry is therefore absent from all of them.",
        )
    return (
        FAIL,
        evidence,
        "Could not locate all expected registry consumers in the installed source; the list/status/manager "
        "surfaces may differ from the analysed version.",
    )


def _check_gateway_hook(nanobot_dir: Path | None) -> tuple[str, dict[str, Any], str]:
    path, source = _read_installed_source(nanobot_dir, "cli/gateway_runtime.py")
    if source is None:
        return UNKNOWN, {"file": str(path) if path else None}, "Installed nanobot/cli/gateway_runtime.py could not be read."
    tree = ast.parse(source)
    manager_calls: list[dict[str, Any]] = []
    run_claimed_params: list[str] | None = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            name = (
                func.id
                if isinstance(func, ast.Name)
                else (func.attr if isinstance(func, ast.Attribute) else None)
            )
            if name == "ChannelManager":
                manager_calls.append(
                    {
                        "line": node.lineno,
                        "positional_arg_count": len(node.args),
                        "keywords": [kw.arg for kw in node.keywords if kw.arg],
                    }
                )
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "_run_claimed_gateway":
            run_claimed_params = [arg.arg for arg in (node.args.args + node.args.kwonlyargs)]
    injection_keywords = {"channels", "channel_plugins", "runtime_services", "channel_factory", "plugins"}
    injection_kwargs = sorted(
        {
            kw
            for call in manager_calls
            for kw in call["keywords"]
            if kw in injection_keywords
        }
    )
    hook_patterns = ("register_channel", "channel_plugins", "external_channels", "channel_factory", "runtime_services", "add_channel")
    hook_hits = _line_hits(source, "|".join(re.escape(pattern) for pattern in hook_patterns))
    run_claimed_injection_params = sorted(set(run_claimed_params or []) & injection_keywords)
    evidence = {
        "file": str(path),
        "channel_manager_calls": manager_calls,
        "run_claimed_gateway_parameters": run_claimed_params,
        "run_claimed_gateway_injection_parameters": run_claimed_injection_params,
        "channel_manager_injection_kwargs": injection_kwargs,
        "hook_search_patterns": list(hook_patterns),
        "hook_search_hits": hook_hits,
        "gateway_mentions_discover_plugins": bool(_line_hits(source, r"\bdiscover_plugins\b")),
    }
    hook_found = bool(injection_kwargs or run_claimed_injection_params or hook_hits)
    if hook_found:
        return (
            PASS,
            evidence,
            "A channel injection/registration hook was located in the upstream gateway source.",
        )
    return (
        FAIL,
        evidence,
        "No public channel injection/registration hook found: `_run_claimed_gateway` constructs ChannelManager "
        "directly and exposes no channel/plugin/runtime-services parameter; channels are discovered inside "
        "ChannelManager via discover_plugins(). On the unpatched 0.5.0 an external channel cannot be loaded by "
        "the upstream gateway; on the patched wheel the gateway still constructs ChannelManager directly, and "
        "entry-point discovery inside ChannelManager is what makes the external channel load (see "
        "runtime_loading / gateway_external_channel_path).",
    )


def _check_entrypoint_discovery_dynamic(fake: dict[str, Any]) -> tuple[str, dict[str, Any], str]:
    name = fake["name"]
    try:
        from nanobot.channels import registry as registry_module
    except Exception as exc:
        return UNKNOWN, _error_evidence(exc), "Could not import nanobot.channels.registry."
    visible = _entry_points(ENTRY_POINT_GROUP)
    visible_names = [ep["name"] for ep in visible]
    evidence: dict[str, Any] = {
        "external_channel_name": name,
        "temporary_distribution": {
            "name": fake["distribution_name"],
            "version": fake["distribution_version"],
            "entry_point": fake["entry_point"],
            "root": fake["root"],
            "entry_points_txt": fake["entry_points_txt"],
        },
        "entry_points_group": ENTRY_POINT_GROUP,
        "entry_points_visible_to_importlib_metadata": visible_names,
        "external_entry_point_visible": name in visible_names,
    }
    try:
        plugins = registry_module.discover_plugins()
    except Exception as exc:
        evidence["discover_plugins_error"] = f"{type(exc).__name__}: {exc}"
        return UNKNOWN, evidence, "discover_plugins() raised; see evidence."
    evidence["discover_plugins_names"] = sorted(plugins)
    evidence["discover_plugins_count"] = len(plugins)
    plugin = plugins.get(name)
    evidence["external_discovered"] = plugin is not None
    if plugin is not None:
        descriptor: dict[str, Any] = {
            "name": getattr(plugin, "name", None),
            "display_name": getattr(plugin, "display_name", None),
            "runtime": getattr(plugin, "runtime", None),
            "factory": getattr(plugin, "factory", None),
        }
        evidence["external_plugin_descriptor"] = descriptor
        try:
            channel_cls = plugin.load_channel_class()
            evidence["external_runtime_class"] = f"{channel_cls.__module__}:{channel_cls.__qualname__}"
            evidence["external_runtime_class_valid"] = True
        except Exception as exc:
            evidence["external_runtime_class_error"] = f"{type(exc).__name__}: {exc}"
            evidence["external_runtime_class_valid"] = False
    try:
        targeted = registry_module.discover_plugins({name})
        evidence["targeted_discover_plugins_names"] = sorted(targeted)
    except Exception as exc:
        evidence["targeted_discover_plugins_error"] = f"{type(exc).__name__}: {exc}"
    if not evidence["external_entry_point_visible"]:
        return (
            UNKNOWN,
            evidence,
            "The temporary external entry point is not visible to importlib.metadata in this interpreter; "
            "dynamic discovery cannot be judged (environment/importlib issue, not a registry result).",
        )
    if evidence["external_discovered"]:
        return (
            PASS,
            evidence,
            "The temporary external channel entry point (visible in importlib.metadata) is returned by "
            "discover_plugins(); the runtime target also resolves to a BaseChannel subclass.",
        )
    return (
        FAIL,
        evidence,
        "The temporary external channel entry point is visible to importlib.metadata, but discover_plugins() "
        "does not return it: the installed registry only scans built-in channel packages.",
    )


def _check_di_factory_contract(fake: dict[str, Any]) -> tuple[str, dict[str, Any], str]:
    from nanobot.channels.manager import ChannelManager
    from nanobot.channels.plugin import ChannelPlugin

    name = fake["name"]
    evidence: dict[str, Any] = {"external_channel_name": name}
    fields = [field.name for field in dataclasses.fields(ChannelPlugin)] if dataclasses.is_dataclass(ChannelPlugin) else []
    has_factory_field = "factory" in fields
    load_channel_factory = getattr(ChannelPlugin, "load_channel_factory", None)
    has_load_channel_factory = callable(load_channel_factory)
    evidence["channel_plugin_fields"] = fields
    evidence["has_factory_field"] = has_factory_field
    evidence["has_load_channel_factory"] = has_load_channel_factory
    if has_load_channel_factory:
        try:
            evidence["load_channel_factory_source_line"] = inspect.getsourcelines(load_channel_factory)[1]
        except Exception:
            pass

    context_info: dict[str, Any] = {
        "imported_from_nanobot_channels": False,
        "imported_from_nanobot_channels_context": False,
        "fields": [],
        "has_services_field": False,
    }
    context_cls: Any = None
    try:
        from nanobot.channels import ChannelRuntimeContext as _ContextFromPackage

        context_cls = _ContextFromPackage
        context_info["imported_from_nanobot_channels"] = True
    except Exception as exc:
        context_info["import_from_nanobot_channels_error"] = f"{type(exc).__name__}: {exc}"
    try:
        from nanobot.channels.context import ChannelRuntimeContext as _ContextFromModule

        context_info["imported_from_nanobot_channels_context"] = True
        if context_cls is None:
            context_cls = _ContextFromModule
    except Exception as exc:
        context_info["import_from_nanobot_channels_context_error"] = f"{type(exc).__name__}: {exc}"
    if context_cls is not None:
        if dataclasses.is_dataclass(context_cls):
            context_fields = [field.name for field in dataclasses.fields(context_cls)]
        else:
            context_fields = list(getattr(context_cls, "__annotations__", {}))
        context_info["fields"] = context_fields
        context_info["has_services_field"] = "services" in context_fields
        context_info["module"] = getattr(context_cls, "__module__", None)
        context_info["qualname"] = getattr(context_cls, "__qualname__", None)
        with suppress(Exception):
            context_info["source_file"] = inspect.getsourcefile(context_cls)
            context_info["source_line"] = inspect.getsourcelines(context_cls)[1]
    evidence["channel_runtime_context"] = context_info

    manager_init = inspect.signature(ChannelManager.__init__)
    has_runtime_services = "runtime_services" in manager_init.parameters
    evidence["channel_manager_init"] = {
        "has_runtime_services": has_runtime_services,
        "parameters": list(manager_init.parameters),
        "source_file": inspect.getsourcefile(ChannelManager.__init__),
        "source_line": inspect.getsourcelines(ChannelManager.__init__)[1],
    }

    dynamic: dict[str, Any] = {"attempted": False}
    if has_factory_field and has_load_channel_factory:
        dynamic["attempted"] = True
        try:
            plugin = ChannelPlugin(
                name=name,
                display_name=EXTERNAL_CHANNEL_DISPLAY_NAME,
                runtime=f"{name}.runtime:ProbeExternalChannel",
                factory=f"{name}.factory:create_channel",
            )
            factory = plugin.load_channel_factory()
            dynamic["resolved"] = True
            dynamic["callable"] = callable(factory)
            dynamic["target"] = f"{getattr(factory, '__module__', '')}:{getattr(factory, '__qualname__', getattr(factory, '__name__', type(factory).__name__))}"
        except Exception as exc:
            dynamic["resolved"] = False
            dynamic["error"] = f"{type(exc).__name__}: {exc}"
    evidence["dynamic_factory_resolution"] = dynamic

    required = {
        "channel_plugin_factory_field": has_factory_field,
        "channel_plugin_load_channel_factory": has_load_channel_factory,
        "channel_runtime_context_exported_from_nanobot_channels": context_info["imported_from_nanobot_channels"],
        "channel_runtime_context_has_services": context_info["has_services_field"],
        "channel_manager_accepts_runtime_services": has_runtime_services,
        "factory_target_resolves_to_callable": dynamic.get("callable") is True,
    }
    evidence["required"] = required
    missing = [key for key, value in required.items() if not value]
    if missing:
        return (
            FAIL,
            evidence,
            "DI/factory contract elements missing on the installed distribution: " + ", ".join(missing),
        )
    return (
        PASS,
        evidence,
        "ChannelPlugin.factory/load_channel_factory, ChannelRuntimeContext (with services) exported from "
        "nanobot.channels, and ChannelManager(runtime_services=...) are all present; the factory target resolves "
        "to a callable.",
    )


def _check_runtime_loading(fake: dict[str, Any], work_root: Path) -> tuple[str, dict[str, Any], str]:
    from nanobot.bus.queue import MessageBus
    from nanobot.channels.manager import ChannelManager
    from nanobot.channels.registry import discover_plugins
    from nanobot.config.schema import Config

    name = fake["name"]
    work = work_root / "runtime-loading"
    work.mkdir(parents=True, exist_ok=True)
    config_path = work / "config.json"
    config = Config(channels={"websocket": {"enabled": False}, name: {"enabled": True}})
    bind_source_path = getattr(config, "bind_source_path", None)
    if callable(bind_source_path):
        bind_source_path(config_path)

    init_signature = inspect.signature(ChannelManager.__init__)
    runtime_services_supported = "runtime_services" in init_signature.parameters
    marker = _RUNTIME_SERVICES_MARKER_VALUE
    manager_kwargs: dict[str, Any] = {"config_path": config_path}
    if runtime_services_supported:
        manager_kwargs["runtime_services"] = {_RUNTIME_SERVICES_MARKER_KEY: marker}

    try:
        plugin = discover_plugins({name}).get(name)
    except Exception:
        plugin = None
    factory_declared = bool(getattr(plugin, "factory", None)) if plugin is not None else False

    evidence: dict[str, Any] = {
        "external_channel_name": name,
        "config_enabled_channels": [name],
        "runtime_services_supported": runtime_services_supported,
        "runtime_services_passed": runtime_services_supported,
        "runtime_services_marker_value": marker,
        "factory_declared_in_entry_point_descriptor": factory_declared,
        "manager_config_path": str(config_path),
        "gateway_path": (
            "nanobot.cli.gateway_runtime._run_claimed_gateway constructs ChannelManager directly; "
            "ChannelManager._init_channels calls discover_plugins() and builds enabled channels"
        ),
    }
    try:
        manager = ChannelManager(config, MessageBus(), **manager_kwargs)
    except Exception as exc:
        evidence["manager_construction_error"] = f"{type(exc).__name__}: {exc}"
        return FAIL, evidence, "ChannelManager construction failed with the external channel enabled in config."

    loaded = name in manager.channels
    channel = manager.get_channel(name)
    context = getattr(channel, "context", None) if channel is not None else None
    services = getattr(context, "services", None) if context is not None else None
    services_map: dict[str, Any] | None = None
    if services is not None:
        with suppress(Exception):
            services_map = dict(services)
    marker_delivered = bool(services_map and services_map.get(_RUNTIME_SERVICES_MARKER_KEY) == marker)
    evidence.update(
        {
            "manager_channels": sorted(manager.channels),
            "enabled_channels": list(manager.enabled_channels),
            "external_channel_auto_loaded": loaded,
            "channel_class": type(channel).__name__ if channel is not None else None,
            "channel_module": type(channel).__module__ if channel is not None else None,
            "factory_context_delivered": context is not None,
            "context_type": type(context).__name__ if context is not None else None,
            "context_services": services_map,
            "runtime_services_marker_delivered": marker_delivered,
        }
    )
    conditions: dict[str, bool] = {"external_channel_auto_loaded": loaded}
    if factory_declared:
        conditions["factory_context_delivered"] = context is not None
        if runtime_services_supported:
            conditions["runtime_services_marker_delivered"] = marker_delivered
    evidence["conditions"] = conditions
    if all(conditions.values()):
        return (
            PASS,
            evidence,
            "A fresh ChannelManager with the external channel enabled in config auto-constructed it from the "
            "entry point; its factory received a ChannelRuntimeContext, and the injected runtime_services "
            "marker reached the channel (when runtime_services is supported).",
        )
    if not loaded:
        return (
            FAIL,
            evidence,
            "The external channel was enabled in config but a fresh ChannelManager did not construct it: the "
            "installed registry only scans built-in channel packages. This is the runtime-loading gap that "
            "requires an upstream patch.",
        )
    return (
        FAIL,
        evidence,
        "The external channel was constructed, but the factory/context/runtime-services contract was not "
        "delivered as declared; see evidence.conditions.",
    )


async def _check_shim_constructor_injection(timeout: float) -> tuple[str, dict[str, Any], str]:
    from nanobot.channels.base import BaseChannel

    shim = importlib.import_module("nanoca_stage_a.shim")
    executor = shim.PassthroughShimExecutor()
    bus = shim.MessageBus()
    channel = shim.build_shim_channel(executor=executor, bus=bus)

    evidence: dict[str, Any] = {
        "shim_channel_name": getattr(shim, "SHIM_CHANNEL_NAME", None),
        "channel_class": f"{type(channel).__module__}:{type(channel).__qualname__}",
        "is_base_channel_subclass": isinstance(channel, BaseChannel),
        "executor_class": f"{type(executor).__module__}:{type(executor).__qualname__}",
        "executor_injected_via_constructor": getattr(channel, "executor", None) is executor,
        "executor_identity": f"{type(channel.executor).__name__}:{id(channel.executor)}",
        "declared_capabilities": list(getattr(shim, "SHIM_CAPABILITIES", ())),
        "declared_limitations": list(getattr(shim, "SHIM_LIMITATIONS", ())),
    }
    try:
        returned = await asyncio.wait_for(
            channel.receive("user-1", "chat-1", "hello shim"),
            timeout=timeout,
        )
        inbound = await asyncio.wait_for(bus.consume_inbound(), timeout=timeout)
        evidence.update(
            {
                "handle_message_returned": bool(returned),
                "executor_call_count": len(executor.calls),
                "executor_received_envelope": executor.calls[0] is channel.received[0] if executor.calls and channel.received else None,
                "inbound_message": {
                    "channel": inbound.channel,
                    "sender_id": inbound.sender_id,
                    "chat_id": inbound.chat_id,
                    "content": inbound.content,
                },
            }
        )
        ok = (
            evidence["is_base_channel_subclass"]
            and evidence["executor_injected_via_constructor"]
            and evidence["handle_message_returned"]
            and evidence["executor_call_count"] == 1
            and inbound.channel == channel.name
            and inbound.content == "hello shim"
        )
        if ok:
            return (
                PASS,
                evidence,
                "Public-API construction with a constructor-injected executor works; the shim channel handles "
                "an inbound message through the inherited BaseChannel._handle_message hook and the executor "
                "receives the envelope.",
            )
        return FAIL, evidence, "Shim constructor injection / inbound handling did not behave as expected."
    except Exception as exc:
        evidence.update(_error_evidence(exc))
        return FAIL, evidence, "Shim constructor injection check raised; see evidence."


async def _check_shim_manager_lifecycle(work_root: Path, timeout: float) -> tuple[str, dict[str, Any], str]:
    from nanobot.bus.events import OutboundMessage

    shim = importlib.import_module("nanoca_stage_a.shim")
    work = work_root / "shim-lifecycle"
    work.mkdir(parents=True, exist_ok=True)
    config_path = work / "config.json"
    bus = shim.MessageBus()
    manager = shim.build_shim_manager(config_path=config_path, bus=bus)
    channels_before = sorted(manager.channels)
    executor = shim.PassthroughShimExecutor()
    channel = shim.build_shim_channel(executor=executor, bus=bus)
    shim.register_channel(manager, channel)

    evidence: dict[str, Any] = {
        "shim_channel_name": channel.name,
        "manager_channels_before_injection": channels_before,
        "manager_channels_after_injection": sorted(manager.channels),
        "get_channel_returns_injected_channel": manager.get_channel(channel.name) is channel,
        "enabled_channels_contains_shim": channel.name in manager.enabled_channels,
        "manager_status_before_start": manager.get_status().get(channel.name),
        "outbound_message_content": "shim outbound ping",
        "lifecycle_owner": "nanobot.channels.manager.ChannelManager.start_all/stop_all",
    }
    start_task: asyncio.Task[None] | None = None
    started = False
    running_during = False
    sent = False
    stopped = False
    start_task_done = False
    error: str | None = None
    try:
        start_task = asyncio.create_task(manager.start_all())
        started = await channel.wait_started(timeout=timeout)
        if not started:
            raise asyncio.TimeoutError("shim channel was not started by ChannelManager.start_all()")
        running_during = channel.is_running
        await bus.publish_outbound(
            OutboundMessage(channel=channel.name, chat_id="chat-1", content="shim outbound ping")
        )
        sent = await channel.wait_for_sent(timeout=timeout)
        if not sent:
            raise asyncio.TimeoutError("outbound message was not dispatched to the injected shim channel")
        await asyncio.wait_for(manager.stop_all(), timeout=timeout)
        await asyncio.wait_for(start_task, timeout=timeout)
        stopped = (not channel.is_running) and channel.stop_count >= 1
        start_task_done = start_task.done()
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        evidence["error"] = error
    finally:
        if start_task is not None and not start_task.done():
            with suppress(Exception):
                await asyncio.wait_for(manager.stop_all(), timeout=5.0)
            with suppress(Exception):
                await asyncio.wait_for(start_task, timeout=5.0)
            if not start_task.done():
                start_task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await start_task
    evidence.update(
        {
            "started": started,
            "running_during_manager_lifecycle": running_during,
            "start_count": channel.start_count,
            "stop_count": channel.stop_count,
            "outbound_dispatched": sent,
            "sent_message_contents": [message.content for message in channel.sent],
            "stopped": stopped,
            "start_all_task_done": start_task_done,
            "error": error,
        }
    )
    ok = all(
        [
            evidence["get_channel_returns_injected_channel"],
            evidence["enabled_channels_contains_shim"],
            started,
            running_during,
            sent,
            stopped,
            start_task_done,
            error is None,
        ]
    )
    if ok:
        return (
            PASS,
            evidence,
            "A prebuilt shim channel registered into manager.channels is started and stopped by "
            "ChannelManager.start_all()/stop_all(), and outbound messages are dispatched to it by the manager.",
        )
    return FAIL, evidence, "Shim ChannelManager lifecycle/dispatch did not behave as expected; see evidence."


def _check_shim_discoverability(work_root: Path) -> tuple[str, dict[str, Any], str]:
    shim = importlib.import_module("nanoca_stage_a.shim")
    name = shim.SHIM_CHANNEL_NAME
    in_registry = shim.shim_channel_discovered()
    work = work_root / "shim-discoverability"
    work.mkdir(parents=True, exist_ok=True)
    autoloaded = shim.upstream_manager_autoloads(config_path=work / "config.json")
    entry_point_names = [ep["name"] for ep in _entry_points(ENTRY_POINT_GROUP)]
    evidence: dict[str, Any] = {
        "shim_channel_name": name,
        "entry_point_group": ENTRY_POINT_GROUP,
        "entry_point_names": entry_point_names,
        "shim_channel_has_entry_point": name in entry_point_names,
        "discover_plugins_contains_shim": in_registry,
        "fresh_manager_with_config_enabled_autoloads_shim": autoloaded,
        "declared_capabilities": list(getattr(shim, "SHIM_CAPABILITIES", ())),
        "declared_limitations": list(getattr(shim, "SHIM_LIMITATIONS", ())),
    }
    if in_registry or autoloaded:
        return (
            PASS,
            evidence,
            "The upstream registry/discovery path sees the shim channel; this would make a shim-only "
            "integration viable.",
        )
    return (
        FAIL,
        evidence,
        "The shim channel is neither returned by discover_plugins() nor auto-loaded from config by a fresh "
        "ChannelManager. This confirms the shim limitation (expected on unpatched 0.5.0 and still true on the "
        "patched wheel, because a shim channel has no 'nanobot.channels' entry point).",
    )


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #


def _execute_sync(
    checks: list[dict[str, Any]],
    check_id: str,
    method: str,
    fn: Callable[[], tuple[str, dict[str, Any], str]],
) -> dict[str, Any]:
    try:
        status, evidence, notes = fn()
    except Exception as exc:
        status, evidence, notes = UNKNOWN, _error_evidence(exc), "Probe check raised; recorded as UNKNOWN instead of aborting."
    check = _make_check(check_id, method, status, evidence, notes)
    checks.append(check)
    return check


async def _execute_async(
    checks: list[dict[str, Any]],
    check_id: str,
    method: str,
    fn: Callable[[], Any],
) -> dict[str, Any]:
    try:
        status, evidence, notes = await fn()
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        status, evidence, notes = UNKNOWN, _error_evidence(exc), "Probe check raised; recorded as UNKNOWN instead of aborting."
    check = _make_check(check_id, method, status, evidence, notes)
    checks.append(check)
    return check


def compute_verdicts(checks: list[dict[str, Any]], environment: dict[str, Any]) -> dict[str, bool]:
    """Derive the probe verdicts from check statuses and environment metadata."""
    by_id = {check["id"]: check["status"] for check in checks}

    def passed(check_id: str) -> bool:
        return by_id.get(check_id) == PASS

    public_extension = passed("public_extension")
    external_discovery = passed("entrypoint_discovery_static") and passed("entrypoint_discovery_dynamic")
    di_contract = passed("di_factory_contract")
    runtime_loading = passed("runtime_loading")
    shim_partial = passed("shim_constructor_injection") and passed("shim_manager_lifecycle")
    shim_sufficient = (
        shim_partial and passed("shim_discoverable_by_upstream") and passed("gateway_injection_hook")
    )
    patch_present = external_discovery and di_contract
    patch_required = public_extension and not runtime_loading
    nanobot_info = environment.get("nanobot") or {}
    distribution_version = str(nanobot_info.get("distribution_version") or "")
    local_version = "+" in distribution_version
    zero_patch_possible = (
        patch_present
        and runtime_loading
        and bool(distribution_version)
        and not local_version
    )
    return {
        "PUBLIC_EXTENSION": public_extension,
        "EXTERNAL_CHANNEL_DISCOVERY": external_discovery,
        "DI_CONTRACT": di_contract,
        "RUNTIME_LOADING": runtime_loading,
        "SHIM_PARTIAL_CAPABILITY": shim_partial,
        "SHIM_SUFFICIENT": shim_sufficient,
        "PATCH_PRESENT": patch_present,
        "PATCH_REQUIRED": patch_required,
        "ZERO_PATCH_POSSIBLE": zero_patch_possible,
    }


def _parse_expectation(expectation: str) -> dict[str, bool]:
    if expectation == "baseline":
        return {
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
    if expectation == "patched":
        return {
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
    raise ValueError(f"unknown expectation: {expectation!r}")


def _expectation_failures(report: dict[str, Any], expectation: str) -> list[str]:
    expected = _parse_expectation(expectation)
    actual = report.get("verdicts", {})
    failures: list[str] = []
    for key, expected_value in expected.items():
        actual_value = actual.get(key)
        if actual_value is not expected_value:
            failures.append(f"{key}: expected {expected_value}, got {actual_value}")
    return failures


async def run_probe_async(
    *,
    label: str | None = None,
    keep_temp: bool = False,
    work_root: Path | str | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Async entry point for the probe (use from an existing event loop)."""
    started_at = time.monotonic()
    checks: list[dict[str, Any]] = []

    if work_root is None:
        temp_root = Path(tempfile.mkdtemp(prefix="nanoca-probe-"))
        cleanup_temp_root = not keep_temp
    else:
        temp_root = Path(work_root)
        temp_root.mkdir(parents=True, exist_ok=True)
        cleanup_temp_root = False

    environment = _collect_environment(label=label, timeout=timeout, keep_temp=keep_temp)
    nanobot_info = environment["nanobot"]
    nanobot_dir = _nanobot_package_dir()

    try:
        _execute_sync(
            checks,
            "installed_nanobot_origin",
            "importlib.metadata distribution + nanobot import origin",
            lambda: _check_installed_nanobot_origin(nanobot_info),
        )
        _execute_sync(
            checks,
            "public_extension",
            "import + inspect public classes from installed nanobot",
            _check_public_extension,
        )
        _execute_sync(
            checks,
            "tools_entrypoint_precedent",
            "static source inspection of installed nanobot/agent/tools/loader.py",
            lambda: _check_tools_entrypoint_precedent(nanobot_dir),
        )
        static_discovery = _execute_sync(
            checks,
            "entrypoint_discovery_static",
            "static source inspection of installed nanobot/channels/registry.py",
            lambda: _check_entrypoint_discovery_static(nanobot_dir),
        )
        consumers_check = _execute_sync(
            checks,
            "discovery_consumers_static",
            "AST call-site inspection of installed registry consumers (manager, CLI, onboarding, features)",
            lambda: _check_discovery_consumers_static(nanobot_dir),
        )
        gateway_check = _execute_sync(
            checks,
            "gateway_injection_hook",
            "static AST/source inspection of installed nanobot/cli/gateway_runtime.py",
            lambda: _check_gateway_hook(nanobot_dir),
        )

        # Dynamic checks use a temporary external channel distribution on sys.path.
        with external_channel_plugin_env(keep_temp=keep_temp) as fake:
            environment["external_channel_simulation"] = {
                "name": fake["name"],
                "distribution": fake["distribution_name"],
                "distribution_version": fake["distribution_version"],
                "entry_point": fake["entry_point"],
                "entry_point_group": fake["entry_point_group"],
                "root": fake["root"],
            }
            dynamic_discovery = _execute_sync(
                checks,
                "entrypoint_discovery_dynamic",
                "temporary fake external channel package + dist-info on sys.path; importlib.metadata + discover_plugins()",
                lambda: _check_entrypoint_discovery_dynamic(fake),
            )
            _execute_sync(
                checks,
                "di_factory_contract",
                "dataclass/signature introspection + dynamic factory resolution",
                lambda: _check_di_factory_contract(fake),
            )
            runtime_check = _execute_sync(
                checks,
                "runtime_loading",
                "fresh ChannelManager with external channel enabled in config; entry-point auto-load + factory context",
                lambda: _check_runtime_loading(fake, temp_root),
            )

        # Derived composition check: gateway -> ChannelManager -> discovery -> auto-load.
        gateway_evidence = gateway_check["evidence"]
        consumers_evidence = consumers_check["evidence"]
        dynamic_evidence = dynamic_discovery["evidence"]
        runtime_evidence = runtime_check["evidence"]
        gateway_constructs_manager = bool(gateway_evidence.get("channel_manager_calls"))
        manager_init_uses_discovery = bool(consumers_evidence.get("manager_init_uses_discover_plugins"))
        external_discovered = bool(dynamic_evidence.get("external_discovered"))
        external_auto_loaded = bool(runtime_evidence.get("external_channel_auto_loaded"))
        derived_conditions = {
            "gateway_constructs_channel_manager": gateway_constructs_manager,
            "manager_init_uses_discover_plugins": manager_init_uses_discovery,
            "external_entry_point_discovered": external_discovered,
            "external_channel_auto_loaded_from_config": external_auto_loaded,
        }
        derived_status = PASS if all(derived_conditions.values()) else FAIL
        derived_evidence = {
            **derived_conditions,
            "gateway_channel_manager_call_lines": [
                call["line"] for call in gateway_evidence.get("channel_manager_calls", [])
            ],
            "gateway_run_claimed_injection_parameters": gateway_evidence.get(
                "run_claimed_gateway_injection_parameters", []
            ),
            "manager_discover_plugins_call_lines": [
                site["line"]
                for site in consumers_evidence.get("call_sites", {}).get("manager", [])
                if site.get("call") == "discover_plugins"
            ],
            "external_discovered_plugin_names": dynamic_evidence.get("discover_plugins_names", []),
            "external_auto_loaded_channel": runtime_evidence.get("external_channel_auto_loaded"),
            "full_gateway_process_started": False,
        }
        derived_notes = (
            "Derived composition check (not a full gateway process): gateway source constructs ChannelManager "
            "directly, ChannelManager._init_channels calls discover_plugins(), the temporary external entry point "
            "is discovered, and a fresh ChannelManager auto-loads it from config. This is the mechanism by which "
            "the upstream gateway loads an entry-point channel on the patched wheel; a full `nanobot gateway` "
            "run is NOT_RUN in this probe (covered by the separate verification matrix)."
            if derived_status == PASS
            else "Gateway path cannot load an external channel on this installed distribution: the gateway "
            "constructs ChannelManager directly, and either the external entry point is not discovered or "
            "ChannelManager does not auto-load it. A full `nanobot gateway` run is NOT_RUN in this probe."
        )
        checks.append(
            _make_check(
                "gateway_external_channel_path",
                "derived: static gateway/manager wiring + dynamic entry-point discovery + dynamic manager auto-load",
                derived_status,
                derived_evidence,
                derived_notes,
            )
        )

        await _execute_async(
            checks,
            "shim_constructor_injection",
            "public-API shim channel construction + executor injection + inbound handling",
            lambda: _check_shim_constructor_injection(timeout),
        )
        await _execute_async(
            checks,
            "shim_manager_lifecycle",
            "shim channel registered into manager.channels; ChannelManager.start_all/stop_all + outbound dispatch",
            lambda: _check_shim_manager_lifecycle(temp_root, timeout),
        )
        _execute_sync(
            checks,
            "shim_discoverable_by_upstream",
            "upstream discover_plugins() and fresh ChannelManager auto-load for the shim channel",
            lambda: _check_shim_discoverability(temp_root),
        )

        verdicts = compute_verdicts(checks, environment)
        report: dict[str, Any] = {
            "schema": PROBE_SCHEMA,
            "schema_version": PROBE_SCHEMA_VERSION,
            "probe": environment.pop("probe"),
            "environment": environment,
            "checks": checks,
            "verdicts": verdicts,
            "verdict_basis": _VERDICT_BASIS,
            "verdict_notes": _VERDICT_NOTES,
        }
        report["probe"]["duration_seconds"] = round(time.monotonic() - started_at, 3)
        report["probe"]["checks_total"] = len(checks)
        report["probe"]["checks_passed"] = sum(1 for check in checks if check["status"] == PASS)
        report["probe"]["checks_failed"] = sum(1 for check in checks if check["status"] == FAIL)
        report["probe"]["checks_unknown"] = sum(1 for check in checks if check["status"] == UNKNOWN)
        if keep_temp or work_root is not None:
            report["probe"]["temp_root"] = str(temp_root)
        return report
    finally:
        if cleanup_temp_root:
            shutil.rmtree(temp_root, ignore_errors=True)


def run_probe(
    *,
    label: str | None = None,
    keep_temp: bool = False,
    work_root: Path | str | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Run the full probe and return a JSON-serializable report.

    Synchronous entry point for the CLI and tests.  Must not be called from
    inside a running event loop; use ``await run_probe_async(...)`` there.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(
            run_probe_async(label=label, keep_temp=keep_temp, work_root=work_root, timeout=timeout)
        )
    raise RuntimeError(
        "run_probe() was called from a running event loop; use `await run_probe_async(...)` instead."
    )


def write_report(report: dict[str, Any], path: Path | str) -> Path:
    """Write *report* as UTF-8 JSON to *path*, creating parent directories."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def format_summary(report: dict[str, Any]) -> str:
    """Human-readable summary of a probe report (evidence stays in the JSON)."""
    environment = report.get("environment", {})
    probe = report.get("probe", {})
    python_info = environment.get("python", {})
    nanobot_info = environment.get("nanobot", {})
    nanoca_info = environment.get("nanoca", {})
    platform_info = environment.get("platform", {})
    lines: list[str] = []
    lines.append(f"NanoCA integration-path probe ({report.get('schema')})")
    lines.append(
        f"  label: {probe.get('label') or '-'} | generated: {probe.get('generated_at')} | "
        f"duration: {probe.get('duration_seconds', '?')}s"
    )
    lines.append(
        f"  python: {python_info.get('version')} ({python_info.get('implementation')}) | "
        f"{platform_info.get('system')} {platform_info.get('release')} ({platform_info.get('machine')})"
    )
    lines.append(
        f"  nanobot-ai: {nanobot_info.get('distribution_version')} | "
        f"import: {nanobot_info.get('import_file')} | shadowed: {nanobot_info.get('shadowed_by_source_checkout')}"
    )
    lines.append(
        f"  nanoca: {nanoca_info.get('distribution_version') or '(not installed)'} | "
        f"package_version: {nanoca_info.get('package_version')}"
    )
    entry_points = environment.get("entry_points", {}).get(ENTRY_POINT_GROUP, [])
    lines.append(
        f"  installed {ENTRY_POINT_GROUP} entry points: "
        + (", ".join(f"{ep['name']} ({ep['distribution']})" for ep in entry_points) or "(none)")
    )
    lines.append("checks:")
    for check in report.get("checks", []):
        note = f" - {check.get('notes')}" if check.get("notes") else ""
        lines.append(f"  [{check.get('status')}] {check.get('id')}{note}")
    lines.append("verdicts:")
    for key, value in report.get("verdicts", {}).items():
        lines.append(f"  {key}: {str(bool(value)).lower()}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python tools/stage-a/nanoca_stage_a/probe.py",
        description=(
            "Probe the installed nanobot-ai distribution for out-of-tree channel extension points "
            "(public extension vs local shim vs upstream patch)."
        ),
    )
    parser.add_argument("--json", dest="json_path", type=Path, default=None, help="Write the full JSON report to this path.")
    parser.add_argument("--label", default=None, help="Free-form label stored in the report (e.g. baseline, postpatch).")
    parser.add_argument(
        "--expect",
        choices=("baseline", "patched"),
        default=None,
        help="Assert expected verdicts for the environment and exit non-zero on mismatch.",
    )
    parser.add_argument("--keep-temp", action="store_true", help="Keep temporary files (fake external plugin, manager configs).")
    parser.add_argument("--timeout", type=float, default=15.0, help="Per-step async timeout in seconds (default 15).")
    parser.add_argument("--quiet", action="store_true", help="Do not print the human summary to stdout.")
    args = parser.parse_args(argv)

    report = run_probe(label=args.label, keep_temp=args.keep_temp, timeout=args.timeout)
    written: Path | None = None
    if args.json_path is not None:
        written = write_report(report, args.json_path)
    if not args.quiet:
        print(format_summary(report))
        if written is not None:
            print(f"json: {written}")
    failures: list[str] = []
    if args.expect is not None:
        failures = _expectation_failures(report, args.expect)
        if failures:
            for failure in failures:
                print(f"EXPECTATION FAILED: {failure}", file=sys.stderr)
        elif not args.quiet:
            print(f"expectation: {args.expect} OK")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
