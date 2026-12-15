# NanoCA Stage A - integration-path analysis: public extension vs local shim vs minimal upstream patch

Status: evidence-based report for the Stage A corrective PR.

- Date: 2026-12-15
- Repository: `$WORKSPACE` (branch `stage-a/out-of-tree-adapter`)
- Upstream baseline: `nanobot-ai==0.5.0`, tag `v0.5.0`, commit `55265dcede0f97d79f2c68ad61aaa6164d4fe9b3`
- Patched distribution: `nanobot-ai==0.5.0+nanoca.1` built from the pinned commit + `patches/nanobot/` (`0001`, `0002`, `0003`)
- Pinned upstream source (read-only, used for code locators): `$EVIDENCE_ROOT\upstream-src\nanobot-v0.5.0`
- Evidence root: `$EVIDENCE_ROOT\probe`
- Probe schema: `nanoca.integration_probe/v1` (`nanoca/adapters/probe.py`, `run_probe()` / `write_report()`; CLI `python -m nanoca.adapters.probe --json PATH --expect baseline|patched`)
- Probe under test: `nanoca/adapters/probe.py` sha256 `676784A1DB738A323843F27B8F79A580E1B5E355055CEAE6862888B6965C2576`
- Shim under test: `nanoca/adapters/shim.py` sha256 `7C3543623FCBD27138F7847FF0C1AB2A31D2A346BEF0BB8D6BB9092303D30B9A`

> **Evidence path/hash note (P1-01):** absolute local roots in this historical report were
> replaced with `$WORKSPACE`, `$EVIDENCE_ROOT` and `$HOME`; the probe JSON SHA-256 values
> recorded in `env.txt`/`commands.txt` were recomputed over the sanitized LF JSON blobs
> (they differ from the original run-time CRLF working-copy hashes). Commands, OS/tool
> versions, exit codes, check statuses and verdicts are unchanged. See
> [`verification/p1-remediation.md`](verification/p1-remediation.md) and
> [`verification/probe/README.md`](verification/probe/README.md).

The probe/shim hashes are identical in the baseline and post-patch runs, so the
comparison is like-for-like. Every PASS/FAIL below comes from an executed probe
check; the probe reads the **installed distribution** and exercises real
`importlib.metadata` entry points, `discover_plugins()`, `ChannelManager` and
`ChannelManager.start_all()/stop_all()`. Full evidence is in the two JSON
reports listed in [Evidence artifacts](#10-evidence-artifacts-and-reproduction).

---

## 0. Answers at a glance

| Question | Answer | Primary evidence |
| --- | --- | --- |
| What is the final integration path? | **Minimal generic upstream patch** (`nanobot.channels` entry-point discovery + `ChannelPlugin.factory` / `ChannelRuntimeContext` / `ChannelManager(runtime_services=...)`) + NanoCA as an ordinary out-of-tree distribution declaring `nanoca_fixture` in group `nanobot.channels`. NanoCA pins `nanobot-ai==0.5.0+nanoca.1`; its `ChannelRuntime` wrapper passes the executor through `runtime_services`. | Post-patch rulings: `EXTERNAL_CHANNEL_DISCOVERY=true`, `DI_CONTRACT=true`, `RUNTIME_LOADING=true`, `PATCH_PRESENT=true`, `PATCH_REQUIRED=false`; `nanoca_fixture` entry point discovered. |
| Is public extension alone sufficient on unpatched 0.5.0? | **No.** The public classes are importable (`PUBLIC_EXTENSION=true`), but the installed registry scans only built-in packages, there is no factory/context/services contract, and `ChannelManager`/gateway have no external-channel loading path. | Baseline: `EXTERNAL_CHANNEL_DISCOVERY=false`, `DI_CONTRACT=false`, `RUNTIME_LOADING=false`, `PATCH_REQUIRED=true`. |
| Is a local shim sufficient? | **Partial only.** Constructor injection, inbound handling, manual `manager.channels` registration, lifecycle and outbound dispatch work. Discovery/auto-load/CLI/gateway loading do not; a shim requires a NanoCA-owned launcher and would need monkeypatching or duplicated gateway internals to be used by the upstream gateway. | `SHIM_PARTIAL_CAPABILITY=true` in both runs; `SHIM_SUFFICIENT=false` in both; `shim_discoverable_by_upstream=FAIL` in both. |
| What patch was added and why generic? | `0001` entry-point discovery (group `nanobot.channels`, same pattern upstream already uses for `nanobot.tools`), `0002` generic factory/context/runtime-services contract, `0003` generic docs. No SBI/CA names or semantics; `runtime_services` is an untyped host mapping and the factory receives a generic context. | Patch files + lock hashes; post-patch probe checks; [section 5](#5-minimal-generic-upstream-patch). |
| How could zero-patch ever be proven? | Only if an **unmodified upstream release** ships the same extension points and a clean probe run reports `EXTERNAL_CHANNEL_DISCOVERY=true`, `DI_CONTRACT=true`, `RUNTIME_LOADING=true`, `PATCH_PRESENT=true`, `PATCH_REQUIRED=false`, `SHIM_SUFFICIENT=false`, **and** `ZERO_PATCH_POSSIBLE=true` (which requires the installed version to have no local `+...` segment). That has not happened yet; the criteria and procedure are in [section 6](#6-what-would-prove-a-zero-patch-path). | Baseline/post-patch verdicts; synthetic future-release unit test. |
| Any unresolved private API dependency? | No monkeypatch, no fake `nanobot.*` package path, no private manager attributes in probe/shim/NanoCA runtime path. The one residual limitation is a **scope gap**, not a private API dependency: the upstream gateway still does not pass `runtime_services` to `ChannelManager`, so a gateway-loaded external channel gets an empty `services` mapping unless the host constructs `ChannelManager` itself (NanoCA's `ChannelRuntime` does). | [section 7](#7-residual-private-api-dependencies-and-limits). |
| Upgrade implications? | The pin is exact and local (`==0.5.0+nanoca.1`). On an upstream upgrade: re-fetch the pinned commit, rebase the generic patches or retire them if upstream ships equivalent extension points, re-run the baseline + post-patch probes and the integration-path tests as the acceptance gate, update the lock/wheel/tests. | [section 8](#8-upgrade-implications). |

---

## 1. Reading the verdicts (avoiding an apparent contradiction)

The verdicts are deliberately orthogonal. `PUBLIC_EXTENSION=true` in **both**
runs does not mean the unpatched baseline is sufficient, and
`ZERO_PATCH_POSSIBLE=false` in **both** runs does not contradict
`PATCH_PRESENT=true` after the patch.

| Verdict | Baseline (`0.5.0`) | Post-patch (`0.5.0+nanoca.1`) | Definition (computed in `probe.compute_verdicts`) |
| --- | --- | --- | --- |
| `PUBLIC_EXTENSION` | `true` | `true` | `BaseChannel`, `ChannelPlugin`, `ChannelManager` importable from the installed distribution. This is a *surface* check, not a sufficiency claim. |
| `EXTERNAL_CHANNEL_DISCOVERY` | `false` | `true` | Installed `channels/registry.py` uses `entry_points` with group `nanobot.channels` **and** a temporary external plugin's dist-info entry point is returned by `discover_plugins()`. |
| `DI_CONTRACT` | `false` | `true` | `ChannelPlugin.factory` + `load_channel_factory()`, `ChannelRuntimeContext` exported from `nanobot.channels` with a `services` field, `ChannelManager.__init__(runtime_services=...)`, and the factory target resolves to a callable. |
| `RUNTIME_LOADING` | `false` | `true` | A fresh `ChannelManager` with the external channel enabled in config auto-constructs it from the entry point; the factory receives a context and injected `runtime_services` reach the channel. |
| `SHIM_PARTIAL_CAPABILITY` | `true` | `true` | Constructor-injected executor + manual `manager.channels` lifecycle/outbound dispatch work through public API. |
| `SHIM_SUFFICIENT` | `false` | `false` | Partial capability **and** upstream discoverability/auto-load **and** a gateway injection hook. All must hold; none of the latter two do. |
| `PATCH_PRESENT` | `false` | `true` | `EXTERNAL_CHANNEL_DISCOVERY && DI_CONTRACT` in the installed distribution. |
| `PATCH_REQUIRED` | `true` | `false` | `PUBLIC_EXTENSION && !RUNTIME_LOADING`: the public classes exist but runtime loading of an external channel does not work with this installed distribution, so an upstream patch is required. |
| `ZERO_PATCH_POSSIBLE` | `false` | `false` | `PATCH_PRESENT && RUNTIME_LOADING && installed version has no local ("+") segment`: an **unmodified upstream release** already provides the extension points and loading works. Baseline lacks the extension points; our post-patch wheel is a local build (`0.5.0+nanoca.1`), so it is not a zero-patch upstream release. A future public release with the same extension points would report `true`. |

Why `PATCH_REQUIRED=true` on baseline and `PATCH_PRESENT=true` after patching are
both consistent: `PATCH_REQUIRED` describes *the installed baseline's* gap
(nothing in `0.5.0` lets the runtime load an external channel); `PATCH_PRESENT`
describes *the installed wheel* having the extension points (it does, because
our local patch is installed). `ZERO_PATCH_POSSIBLE` asks a stricter question:
could NanoCA drop the patch and pin an ordinary upstream release? Not with
`0.5.0`; not with our local wheel; only with a future upstream release.

`--expect baseline` asserts the baseline verdict set; `--expect patched`
asserts the local-patch verdict set (including `ZERO_PATCH_POSSIBLE=false`,
which is tied to the local `+nanoca.1` version). A future zero-patch proof would
run the probe against a public release and assert the criteria in
[section 6](#6-what-would-prove-a-zero-patch-path) directly (or use a separate
`--expect zero-patch` mode if one is added).

---

## 2. Method and environments

### 2.1 What the probe checks (13 checks)

Static checks read the installed distribution's source (never the pinned
checkout):

- `installed_nanobot_origin` - distribution version, import origin, source-shadowing detection.
- `public_extension` - import and locate `BaseChannel`, `ChannelPlugin`, `ChannelManager`; record fields and init parameters.
- `tools_entrypoint_precedent` - inspect `nanobot/agent/tools/loader.py` for `entry_points(group="nanobot.tools")` (upstream already does this for tools).
- `entrypoint_discovery_static` - inspect installed `nanobot/channels/registry.py` for `entry_points` and the `"nanobot.channels"` group literal; record `pkgutil`/built-in scan lines.
- `discovery_consumers_static` - AST call sites showing which surfaces consume the registry (`ChannelManager._init_channels`, `nanobot plugins list`, `nanobot channels status`, onboarding, optional features).
- `gateway_injection_hook` - AST/source inspection of installed `nanobot/cli/gateway_runtime.py`: how `ChannelManager` is constructed, parameters of `_run_claimed_gateway`, keyword search for channel injection/registration hooks.

Dynamic checks create a **temporary, probe-only external channel distribution**
in a temp directory, prepend it to `sys.path`, and exercise real
`importlib.metadata` entry points. Nothing is installed, no registry function is
monkeypatched, and the temporary dist-info is removed afterwards:

- `entrypoint_discovery_dynamic` - `importlib.metadata.entry_points(group="nanobot.channels")` must show the fake entry point (sanity check that the metadata is real), then `discover_plugins()` must return the fake external plugin. If metadata is not visible the check is `UNKNOWN`, not `FAIL`.
- `di_factory_contract` - dataclass/signature introspection for `factory`, `load_channel_factory()`, `ChannelRuntimeContext` (exported from `nanobot.channels` + `services` field), `runtime_services` parameter, plus dynamic resolution of a factory target to a callable.
- `runtime_loading` - construct a fresh `ChannelManager` with the fake external channel enabled in config (`websocket` disabled) and an injected `runtime_services` marker; assert the manager auto-constructs the channel from the entry point, that its factory received a context, and that the marker reaches the channel's `context.services`.
- `gateway_external_channel_path` - **derived** composition check: gateway source constructs `ChannelManager` directly + `ChannelManager._init_channels` calls `discover_plugins()` + external entry point discovered + fresh manager auto-loads it. It does **not** start a full gateway process (`full_gateway_process_started=false`); a full `nanobot gateway` run is `NOT_RUN` in the probe.
- `shim_constructor_injection` - public-API shim subclass + constructor-injected executor + inbound handling.
- `shim_manager_lifecycle` - register the shim channel into `manager.channels`, run `start_all()`/`stop_all()` as a task, publish an outbound message and observe it on the shim channel.
- `shim_discoverable_by_upstream` - `discover_plugins()` and a fresh config-enabled manager must expose the shim channel (expected `FAIL`: it is not an entry point).

Missing/unpatched APIs are handled gracefully: checks return `FAIL`/`UNKNOWN`
with recorded evidence/traceback; the probe never crashes on an absent API.
A check is `PASS` only when the capability was actually located/exercised.

### 2.2 Baseline environment (public unpatched 0.5.0)

- Clean `uv venv --python 3.12` (Python 3.12.13) with **only** `nanobot-ai==0.5.0` from the public distribution; NanoCA is **not installed** in this venv.
- Probe executed from the repo root with that venv's Python; the repo has no vendored `nanobot/` directory, so `import nanobot` resolves to `baseline\.venv\Lib\site-packages\nanobot\__init__.py` (`shadowed_by_source_checkout=false`).
- Instance home/temp writes directed to the evidence scratch (`TMP`/`TEMP`/`UV_CACHE_DIR`); the probe configures `config_path`/`bind_source_path` under a temp work dir.
- Run: `probe-baseline.json`, exit code 0 with `--expect baseline`. Repro: `probe\baseline\run-baseline.ps1` / `probe\baseline\commands.txt`.

### 2.3 Post-patch environment (patched wheel + NanoCA)

- Lead-provided prebuild venv (`$EVIDENCE_ROOT\lead-prebuild\venv`, Python 3.12.13) containing `nanobot-ai==0.5.0+nanoca.1` (installed from `lead-prebuild\dist\nanobot_ai-0.5.0+nanoca.1-py3-none-any.whl`, sha256 `04841d4983edda9000f38710db10326d051db7066b8c37a9cbf2c5e06caa3084`) and `nanoca==0.1.0` editable, plus pytest/pytest-asyncio.
- Probe executed from the repo root in that venv: `probe-postpatch.json`, exit code 0 with `--expect patched`.
- `nanoca_fixture` entry point is installed by the NanoCA distribution: `nanoca_fixture = nanoca.channels.fixture.plugin:PLUGIN` (see `postpatch\installed-facts.txt`).
- `pytest tests/test_integration_path.py -q` in the same venv: **14 passed** (`postpatch\pytest-integration-path.log`).
- Supplementary CLI run in the same venv: `nanobot plugins list --config <scratch config>` (with `HOME`/`USERPROFILE`/`TMP`/`TEMP` redirected into the evidence scratch) exits 0 and lists `nanoca_fixture | channel | no` among the available channels/features (`postpatch\nanobot-plugins-list.log`; runner `postpatch\run-cli-plugins-list.ps1`). This exercises the real CLI discovery consumer (`cli/commands.py:442-459`) rather than only the probe's temporary plugin.
- Lead separately reported the full repo test suite in that venv: 47 passed (lead-run; not re-run by probe-analyst; 47 was the suite size at probe time — the current gate suite is 51 passed, see `docs/verification/stage-a.md`). Patch apply/build/upstream regression tests are patch-builder/lead ownership and were not re-executed here (`NOT_RUN` for this report); patch hashes were recomputed by probe-analyst and match `upstream/nanobot.lock` (see section 5.1).
- **Final verification gate (added after this probe report; latest verified commit `3e933a0`):**
  the cross-platform gate rebuilt the wheel from the committed lock/patches via
  `scripts/build-upstream-wheel.*`, ran `nanoca verify-pin` (13/13), `nanoca probe`, the
  51-test NanoCA suite (47 at probe time, plus toolchain and public-path tests) and the
  108-test upstream channel regression on **both Windows 11 and Linux (WSL2)** with clean git
  status, and the same gate ran in GitHub Actions (run 49487288200, Ubuntu + Windows PASS,
  0 failed jobs). Final gate wheels: Windows
  `746a9c2f077dbac1d65067eeed2e3df411ad977381231bba8c561f035c159960`, Linux
  `b529aedcc8238ecfc9040e84fcc89d7d6da9720178977d9aca8041e4b521b968`; the post-patch probe
  verdicts above were reproduced on both platforms (`windows/probe-final.json`,
  `linux/probe-final.json`, `ci/*/probe-final.json`, 11 PASS / 2 FAIL). See
  `docs/verification/stage-a.md` and `docs/verification/p1-remediation.md` for raw
  logs, exit codes, counts, Linux wheel/verify-pin evidence and the LF line-ending fix
  found by the Linux run.

---

## 3. Baseline evidence: why public extension is insufficient on 0.5.0

Baseline result: **6 PASS / 7 FAIL / 0 UNKNOWN**; verdicts: `PUBLIC_EXTENSION=true`, `EXTERNAL_CHANNEL_DISCOVERY=false`, `DI_CONTRACT=false`, `RUNTIME_LOADING=false`, `SHIM_PARTIAL_CAPABILITY=true`, `SHIM_SUFFICIENT=false`, `PATCH_PRESENT=false`, `PATCH_REQUIRED=true`, `ZERO_PATCH_POSSIBLE=false`.

### 3.1 The public surface is importable (and that is all it proves)

`public_extension` PASS. `BaseChannel`, `ChannelPlugin`, `ChannelManager` are
importable public names in `nanobot.channels.base`, `nanobot.channels.plugin` and
`nanobot.channels.manager`. Baseline evidence records
`ChannelPlugin` fields:

```text
name, display_name, runtime, connector, setup, management, dependencies,
default_enabled, settings_visible, capabilities, webui, reply_format
```

(no `factory`), and `ChannelManager.__init__` has no `runtime_services`
parameter. Upstream references: `nanobot/channels/plugin.py:21-41` (fields),
`nanobot/channels/manager.py:108-139` (`__init__`),
`nanobot/channels/base.py:29-62` (`BaseChannel`).

The public constructors are enough to build a channel *yourself* (see the shim
in section 4), but they do not give the runtime a way to discover or construct
an external channel.

### 3.2 No external channel discovery

Static: `entrypoint_discovery_static` FAIL. The installed
`nanobot/channels/registry.py` has **no** `entry_points` token and no
`"nanobot.channels"` group literal. Upstream locators:

- `nanobot/channels/registry.py:3` - `import pkgutil`; no `importlib.metadata` import.
- `nanobot/channels/registry.py:20-27` - `_channel_package_names()` walks
  `pkgutil.iter_modules(nanobot.channels.__path__)` and keeps packages with a
  `manifest.py` (`has_channel_package`, `plugin.py:129-133`).
- `nanobot/channels/registry.py:30-44` - `discover_plugins()` only loads those
  built-in packages.

Dynamic: `entrypoint_discovery_dynamic` FAIL. The probe created a real
meta-path-visible external distribution (package + `dist-info` with
`entry_points.txt` in group `nanobot.channels`). Baseline evidence:

```text
entry_points_visible_to_importlib_metadata = ['nanoca_probe_ext']   (the metadata IS visible)
discover_plugins_names = [19 built-in channels only: dingtalk ... whatsapp_agent]
discover_plugins_count = 19
external_discovered = False
```

So the entry point exists in the environment's metadata, but the registry never
looks there. Contrast `tools_entrypoint_precedent` (PASS on both runs):
`nanobot/agent/tools/loader.py:7` imports `entry_points` and
`loader.py:66-87` (line 71) calls `entry_points(group="nanobot.tools")`,
merging tool plugins at `loader.py:94`. Upstream already has the pattern for
tools; channels had no equivalent in `0.5.0`.

### 3.3 No factory / runtime-context / runtime-services contract

`di_factory_contract` FAIL. Baseline evidence (all required elements false):

- `ChannelPlugin` fields contain no `factory`; `load_channel_factory` absent
  (`plugin.py:21-41`, `plugin.py:74-94` resolves only `runtime` to a class).
- `ChannelRuntimeContext`: `ImportError: cannot import name 'ChannelRuntimeContext'
  from 'nanobot.channels'` and `ModuleNotFoundError: No module named
  'nanobot.channels.context'` (`channels/__init__.py:1-18` only exports
  `BaseChannel`).
- `ChannelManager.__init__` has no `runtime_services` parameter
  (`manager.py:108-139`).
- Dynamic factory resolution was not attempted because there is no `factory`
  field/method.

Without such a contract there is no generic way to hand a host-owned dependency
(e.g. NanoCA's executor) to a channel created by the runtime; a channel can only
receive it through direct construction, which the upstream runtime never does.

### 3.4 The manager always discovers built-ins and constructs classes directly

`nanobot/channels/manager.py:303-378` (`_init_channels`) does:

```text
plugins = discover_plugins()                       # manager.py:307
...
cls = plugin.load_channel_class()                  # manager.py:355
self._build_channel(cls, spec.config, ...)         # manager.py:359-364
```

and `_build_channel` (`manager.py:218-301`) constructs
`channel = cls(section, self.bus, **kwargs)` (`manager.py:277`) with only
shared-proxy `network` and the special-case `websocket` gateway kwargs. There is
no plugin map, channel factory, or services parameter. Channels are registered
into `self.channels` (`manager.py:170`, `367-369`); `start_all()`
(`656-675`), `stop_all()` (`721-741`), `get_channel()` (`1218-1220`) and
`enabled_channels` (`1258-1261`) all operate on that mapping.

Consequence: the only way to make the manager run an external channel without
the patch is to mutate the public `manager.channels` mapping after construction
(what the shim does). The manager will then start/stop/dispatch it, but it is
not in plugin discovery, config activation, settings, or status bookkeeping
(its `_channel_owners`/`_channel_runtime_specs` entries are missing; `get_status`
tolerates this via `getattr` defaults, `manager.py:1224-1229`).

### 3.5 The upstream gateway and CLI expose no loading hook

`gateway_injection_hook` FAIL on both runs. `nanobot/cli/gateway_runtime.py`:

- `_run_claimed_gateway` (`gateway_runtime.py:454-473`) takes config, gateway,
  health, WebUI and startup parameters - **no** channels/plugins/services
  parameter.
- It constructs `ChannelManager(...)` directly at `gateway_runtime.py:794-821`
  with two positional args and WebUI/cron/session keyword arguments only
  (baseline evidence: 24 keyword args, none of `channels`, `runtime_services`,
  `channel_plugins`, `channel_factory`, `plugins`).
- No `discover_plugins`, `register_channel`, `add_channel`,
  `external_channels`, `channel_factory` or `runtime_services` reference exists
  in the gateway source (hook search hits: none).
- The gateway reads `channels.enabled_channels` (`gateway_runtime.py:840`) and
  starts the manager's lifecycle; it never injects channels.

Other discovery surfaces consume the same registry
(`discovery_consumers_static` PASS, baseline evidence):

- `ChannelManager._init_channels` -> `discover_plugins` (`manager.py:307`).
- `nanobot plugins list` -> `discover_plugins` (`cli/commands.py:442-459`, call at line 457).
- `nanobot channels status` / `login` -> `discover_all` (`cli/commands.py:385-405` line 398; `408-430` line 421).
- Onboarding -> `discover_all` (`cli/onboard.py:1126-1129`, `1152-1154`).
- Optional-feature enable/checks -> `discover_plugins` (`optional_features.py:407-410`, `432-437`).
- `_onboard_plugins` -> `discover_plugins` (`cli/commands.py:257-280`, line 264).

An external channel that is not in the registry therefore does not appear in
the CLI, onboarding or WebUI feature discovery either.

### 3.6 Runtime loading fails end-to-end on the baseline

`runtime_loading` FAIL. The probe enabled the external channel in config and
built a fresh `ChannelManager` (`websocket` disabled):

```text
manager_channels = []
external_channel_auto_loaded = False
runtime_services_supported = False
```

The manager silently skipped the unknown channel because `discover_plugins()`
did not return it. `gateway_external_channel_path` is therefore FAIL as well.
This is the concrete gap the patch addresses.

**Conclusion:** public extension is sufficient only for a NanoCA-owned launcher
that builds every channel itself; it cannot integrate an out-of-tree channel
into the upstream runtime/CLI/gateway.

---

## 4. Local shim: what it proves and why it is insufficient

`nanoca/adapters/shim.py` uses only public API: `BaseChannel`,
`ChannelManager`, `MessageBus`, `Config`, `OutboundMessage`, and the public
`ChannelManager.channels` mapping. It has no monkeypatch, no fake `nanobot.*`
package path, no copied upstream source, and no private manager attributes
(guarded by `test_shim_uses_only_public_surface_without_monkeypatching`).

### 4.1 What works (baseline and post-patch)

- `shim_constructor_injection` PASS: `ShimChannel(BaseChannel)` is constructed
  with an executor passed to its constructor; `executor_injected_via_constructor=true`,
  `is_base_channel_subclass=true`. `receive()` runs the injected executor and
  publishes the reply through the inherited protected extension hook
  `BaseChannel._handle_message` (`nanobot/channels/base.py:336-415`); the bus
  received `{channel: nanoca_shim, sender_id: user-1, chat_id: chat-1, content: hello shim}`.
- `shim_manager_lifecycle` PASS: a manager built via public API
  (`Config(channels={"websocket": {"enabled": False}})` + explicit
  `config_path` + `bind_source_path` so no `~/.nanobot` write) starts empty;
  after `shim.register_channel(manager, channel)` (a single
  `manager.channels[name] = channel` assignment):
  - `get_channel()` returns the injected channel and `enabled_channels`
    includes it; `get_status()` reports it as `stopped` before start;
  - `manager.start_all()` starts it (`started=true`, `running_during_manager_lifecycle=true`);
  - an outbound `OutboundMessage` published to the bus is dispatched to the
    channel (`sent_message_contents=['shim outbound ping']`);
  - `manager.stop_all()` stops it, unblocks the blocking `start()`, and the
    `start_all()` task completes (`stopped=true`, `start_all_task_done=true`,
    `start_count=1`, `stop_count=1`).
- `SHIM_PARTIAL_CAPABILITY=true` in both runs.

### 4.2 What does not work (baseline and post-patch)

- `shim_discoverable_by_upstream` FAIL in both runs:
  - baseline: `entry_point_names=[]`, `discover_plugins_contains_shim=false`,
    `fresh_manager_with_config_enabled_autoloads_shim=false`;
  - post-patch: `entry_point_names=['nanoca_fixture']`,
    `discover_plugins_contains_shim=false`,
    `fresh_manager_with_config_enabled_autoloads_shim=false`.
- The shim channel is invisible to `discover_plugins()`, so it is also invisible
  to `nanobot plugins list`, `nanobot channels status`, onboarding and WebUI
  discovery (`discovery_consumers_static` evidence).
- `gateway_injection_hook` FAIL in both runs: the upstream gateway constructs
  `ChannelManager` directly and never calls `shim.register_channel`. Making the
  upstream gateway run the shim would require monkeypatching the gateway/manager,
  a fake `nanobot.*` package path, or copying/duplicating gateway composition -
  all forbidden by the contract (and fragile across upgrades).
- The shim needs a NanoCA-owned bootstrap/launcher to create and register the
  channel, which means NanoCA, not Nanobot, owns channel loading. It does not
  participate in config activation/settings, dependency checks, CLI discovery or
  the upstream gateway startup path.

### 4.3 Why the shim is not the final path

`SHIM_SUFFICIENT` requires all of: shim partial capability, upstream
discoverability/auto-load, and a gateway injection hook. The first holds; the
latter two do not, on either the baseline or the patched wheel (the patch
deliberately does not add a gateway injection hook; it makes the *registry*
discoverable so the existing gateway -> `ChannelManager` -> `discover_plugins()`
path loads the external channel as a normal, configured channel).

The probe encodes this: if a future upstream release exposed a channel
registration hook and let the shim register in the registry, the two `FAIL`
checks would turn `PASS` and `SHIM_SUFFICIENT` would become `true` (covered by
the synthetic unit test `test_verdict_derivation_baseline_and_patched`). That is
the zero-patch/shim-only alternative; it is not available in `0.5.0`.

---

## 5. Minimal generic upstream patch

### 5.1 Patch set and artifacts

`patches/nanobot/series` (apply order), with hashes recomputed by probe-analyst
and matching `upstream/nanobot.lock`:

| Order | Patch | SHA-256 | Summary |
| --- | --- | --- | --- |
| 1 | `patches/nanobot/0001-channel-entry-point-discovery.patch` | `91f2ad33038bbdbb849d094ba5c6bc751ba100169030651a2ec5d0dde75644e3` | `channels/registry.py`: discover external `ChannelPlugin` instances from entry points in group `nanobot.channels` and merge into `discover_plugins()`; built-ins win on name collision (warn+skip), invalid entry points warn+skip, `enabled_names` filters entry points; upstream test `tests/channels/test_channel_entry_points.py` + conftest isolation. |
| 2 | `patches/nanobot/0002-channel-factory-runtime-context.patch` | `e795dcbd1cf07e3c3b74cdc51df895d5d899a47845bace14fa674ee0cf8c4378` | New `channels/context.py` with frozen `ChannelRuntimeContext` (`config`, `bus`, `channel_config`, `channel_name`, `runtime_name`, `network`, `services`), lazy export from `nanobot.channels`; `ChannelPlugin.factory` + `load_channel_factory()` + package validation; `ChannelManager(runtime_services=...)` copy-on-construct; factory-built channels via `factory(context)` with result validation, existing settings/progress/runtime-name binding preserved; `_build_channel(..., plugin=None)` backwards compatible; `_init_channels`/`apply_channel_feature_action` pass `plugin=plugin`; upstream tests `tests/channels/test_channel_factory.py`. (Earlier probe/postpatch runs used `c7529f79...`; the final `e795dcbd...` only renames a test service key from `executor` to `marker` for upstream generic-wording compliance — tests are not shipped in the wheel and no production/API behaviour changed. Final lock/build/verification evidence is in `docs/verification/stage-a.md`.) |
| 3 | `patches/nanobot/0003-channel-extension-docs.patch` | `073d30a065d4cc3b969082172a68956645806e984f07a3f84a6ace76beb8ed96` | Generic documentation for out-of-tree channel packages using entry points and factories. |

- Wheel: the probe's post-patch run used the Lead prebuild wheel `$EVIDENCE_ROOT\lead-prebuild\dist\nanobot_ai-0.5.0+nanoca.1-py3-none-any.whl`, sha256 `04841d4983edda9000f38710db10326d051db7066b8c37a9cbf2c5e06caa3084` (recorded in `probe\postpatch\env.txt`), built from the same exact pinned commit `55265dc...` + patches. The final verification gate rebuilds the wheel from the committed lock/patches via `scripts/build-upstream-wheel.*` and records that artifact's SHA-256 in `docs/verification/stage-a.md`; the probe verdicts are reproduced there via `nanoca probe`.
- Lock (`upstream/nanobot.lock`) pins upstream commit, patch hashes, local version `0.5.0+nanoca.1`, wheel filename and license hashes.
- NanoCA pin: `nanobot-ai==0.5.0+nanoca.1` (`pyproject.toml`); entry point `nanobot.channels` -> `nanoca_fixture = nanoca.channels.fixture.plugin:PLUGIN`.

Not re-executed by probe-analyst (`NOT_RUN` here): `git apply --check`/`git apply`
on a fresh checkout, wheel build, upstream regression tests. These belong to
patch-builder/lead; their logs are in `$BUILD_ROOT\`;
the installed wheel in the prebuild venv was independently exercised by this
probe. Patch hashes and the wheel hash were re-verified for this report.

### 5.2 Why the patch is generic (no SBI/CA semantics)

- The entry-point group is `nanobot.channels`, mirroring the existing upstream
  `nanobot.tools` convention (`agent/tools/loader.py:7,66-87`).
- The descriptor contract is generic: an entry point resolves to a
  `ChannelPlugin` instance whose `name` matches the entry point name; built-ins
  take precedence; invalid entries warn and are skipped.
- `ChannelPlugin.factory` is a generic `module:attribute` target with the same
  syntax validation as `runtime`/`connector` (`plugin.py:118-126`); the factory
  receives a generic `ChannelRuntimeContext`.
- `runtime_services` is an untyped `Mapping[str, object]`; upstream never
  interprets service names. NanoCA chooses `"executor"`; the upstream source has
  no `executor`, `nanoca`, `SBI` or `ConnectionAgent` terms.
- `ChannelRuntimeContext` holds only generic runtime data; `services` is
  read-only by convention (`MappingProxyType` copy at build time).
- No upstream source is vendored into NanoCA; patches are applied to a fresh
  pinned checkout outside the repo.

### 5.3 Post-patch evidence: the extension points actually work

Post-patch result: **11 PASS / 2 FAIL / 0 UNKNOWN**; verdicts:
`PUBLIC_EXTENSION=true`, `EXTERNAL_CHANNEL_DISCOVERY=true`, `DI_CONTRACT=true`,
`RUNTIME_LOADING=true`, `SHIM_PARTIAL_CAPABILITY=true`, `SHIM_SUFFICIENT=false`,
`PATCH_PRESENT=true`, `PATCH_REQUIRED=false`, `ZERO_PATCH_POSSIBLE=false`.

Evidence highlights (installed patched wheel, `lead-prebuild\venv`):

- `entrypoint_discovery_static` PASS: installed `registry.py` has
  `from importlib.metadata import entry_points` (line 5),
  `_CHANNEL_ENTRY_POINT_GROUP = "nanobot.channels"` (line 20) and
  `entry_points(group=_CHANNEL_ENTRY_POINT_GROUP)` (line 39); `discover_plugins`
  definition at line 73.
- `entrypoint_discovery_dynamic` PASS:
  `entry_points_visible_to_importlib_metadata=['nanoca_fixture', 'nanoca_probe_ext']`;
  `discover_plugins_names` = 19 built-ins + `nanoca_fixture` + `nanoca_probe_ext`
  (21 total); `external_discovered=true`; fake descriptor carries
  `runtime=nanoca_probe_ext.runtime:ProbeExternalChannel` and
  `factory=nanoca_probe_ext.factory:create_channel`; runtime class resolves.
  The real NanoCA entry point `nanoca_fixture` is discovered in the same call -
  the probe validates the actual fixture, not only its own fake plugin.
- `di_factory_contract` PASS: `ChannelPlugin` fields now end with `factory`;
  `load_channel_factory` present; `ChannelRuntimeContext` importable from both
  `nanobot.channels` and `nanobot.channels.context`, fields
  `['config', 'bus', 'channel_config', 'channel_name', 'runtime_name', 'network', 'services']`,
  `services` present; `ChannelManager.__init__` accepts `runtime_services`;
  dynamic `load_channel_factory()` resolves to a callable
  (`nanoca_probe_ext.factory:create_channel`); all six `required` entries true.
- `runtime_loading` PASS: fresh `ChannelManager` with
  `channels={"websocket": {"enabled": False}, "nanoca_probe_ext": {"enabled": True}}`
  and `runtime_services={"probe_marker": "nanoca-probe-runtime-services"}`
  auto-loads the channel: `manager_channels=['nanoca_probe_ext']`,
  `channel_class=ProbeExternalChannel`, `factory_context_delivered=true`,
  `context_services={'probe_marker': 'nanoca-probe-runtime-services'}`,
  `runtime_services_marker_delivered=true`.
- CLI surface: `nanobot plugins list` in the post-patch venv lists
  `nanoca_fixture` (channel, `enabled=no` because `default_enabled=False`) among
  the built-in channels and optional features, exit code 0
  (`postpatch\nanobot-plugins-list.log`). This confirms the real discovery
  consumer (`cli/commands.py:442-459` -> `discover_plugins()`) sees the
  out-of-tree channel, not only the probe's temporary plugin.
- `gateway_external_channel_path` PASS (derived): gateway still constructs
  `ChannelManager` directly at `gateway_runtime.py:794`
  (`gateway_constructs_channel_manager=true`), manager `_init_channels` calls
  `discover_plugins()` (`manager.py:361,562` in the patched wheel), the external
  entry point is discovered, and the fresh manager auto-loads it from config.
  `full_gateway_process_started=false`: a full `nanobot gateway` process is
  `NOT_RUN` in the probe (covered by the separate verification matrix).
- `gateway_injection_hook` remains FAIL and `shim_discoverable_by_upstream`
  remains FAIL (honest residuals; see section 7).

`gateway_external_channel_path` is explicitly labelled a **derived composition
check** in the report and evidence (`method` + `full_gateway_process_started:
false`); it is not presented as a full gateway execution.

---

## 6. What would prove a zero-patch path

A zero-patch path exists only if the **unmodified upstream release** itself
provides generic external-channel discovery and DI, so NanoCA can pin a public
version and drop `patches/nanobot/`.

### 6.1 Acceptance criteria (all must hold in one clean environment)

Run the probe against a clean venv with the candidate public `nanobot-ai`
release (and NanoCA installed, so its real entry point is present), from the
repo root, with NanoCA packaging (the `nanoca_fixture` entry point) already in
place:

1. `installed_nanobot_origin` PASS (import origin is the installed distribution; no source shadowing).
2. `PUBLIC_EXTENSION` PASS.
3. `entrypoint_discovery_static` PASS and `entrypoint_discovery_dynamic` PASS (real external entry points discovered, including `nanoca_fixture`).
4. `di_factory_contract` PASS (factory + context/services + runtime_services present and resolvable).
5. `runtime_loading` PASS (fresh `ChannelManager` auto-loads an external config-enabled channel; factory context receives runtime_services).
6. `gateway_external_channel_path` PASS (gateway -> manager -> discovery -> auto-load; derived; full gateway run should also be exercised in the verification matrix).
7. `shim_discoverable_by_upstream` and `gateway_injection_hook` may remain FAIL; the entry-point path makes them unnecessary.
8. Verdicts: `EXTERNAL_CHANNEL_DISCOVERY=true`, `DI_CONTRACT=true`, `RUNTIME_LOADING=true`, `PATCH_PRESENT=true`, `PATCH_REQUIRED=false`, `SHIM_SUFFICIENT=false`, and **`ZERO_PATCH_POSSIBLE=true`**.
9. The installed distribution version has **no local `+...` segment** (a public release, not a local build).

`ZERO_PATCH_POSSIBLE` is exactly this conjunction:
`PATCH_PRESENT && RUNTIME_LOADING && version_without_local_segment`.
If any of the extension-point checks fail, the probe reports
`PATCH_REQUIRED=true` and the zero-patch claim is false.

### 6.2 Current status

- Baseline public `0.5.0`: criteria 3-5, 8 fail => `ZERO_PATCH_POSSIBLE=false`, `PATCH_REQUIRED=true`.
- Locally patched `0.5.0+nanoca.1`: criteria 3-5 pass, but the version has a local segment => `ZERO_PATCH_POSSIBLE=false` by definition (it is our patch, not an upstream release). `PATCH_PRESENT=true`, `PATCH_REQUIRED=false`.
- Future upstream release: not tested (`NOT_RUN`). The verdict logic is unit-tested with a synthetic `0.6.0` + passing extension checks, where `ZERO_PATCH_POSSIBLE=true` and `PATCH_REQUIRED=false` (`test_verdict_derivation_baseline_and_patched`).
- `--expect patched` is intentionally specific to the local patch environment and asserts `ZERO_PATCH_POSSIBLE=false`; a future zero-patch run should assert the criteria above directly (or add a dedicated `--expect zero-patch` mode).

A shim-only zero-patch world would instead require `SHIM_SUFFICIENT=true`
(shim discoverable + gateway injection hook); `0.5.0` has neither, and our
minimal patch does not add a gateway hook by design.

---

## 7. Residual private API dependencies and limits

### 7.1 Public surface actually used

| Component | Upstream names used | Public? |
| --- | --- | --- |
| Probe | `nanobot.channels.base.BaseChannel`, `nanobot.channels.plugin.ChannelPlugin`, `nanobot.channels.manager.ChannelManager`, `nanobot.channels.registry.discover_plugins`, `nanobot.channels.ChannelRuntimeContext`, `nanobot.config.schema.Config`, `nanobot.bus.queue.MessageBus`, `nanobot.bus.events.OutboundMessage` | Yes: public modules/classes; `ChannelRuntimeContext` is lazily exported in `nanobot.channels.__all__` after patch 0002. Probe reads installed source files and uses `inspect` only for evidence. |
| Shim | `BaseChannel`, `ChannelManager`, `MessageBus`, `Config`, `OutboundMessage`, `manager.channels`, `manager.get_channel`, `manager.enabled_channels`, `manager.get_status`, `manager.start_all`/`stop_all`; subclass calls inherited `BaseChannel._handle_message` | Yes. `_handle_message` is the protected extension hook upstream channels themselves call (`base.py:336-415`); calling it from a subclass is the normal channel pattern, not a runtime monkeypatch. `manager.channels` is a public mapping attribute (`manager.py:170`), used by `get_channel`/`enabled_channels`/`get_status` and upstream tests. |
| NanoCA runtime (`nanoca/runtime/channel_runtime.py`) | `ChannelManager(config, bus, runtime_services=..., config_path=...)`, `start_all`, `stop_all`, `get_status`, `get_channel`, `enabled_channels` | Yes; `runtime_services` and `config_path` are public keyword parameters after patch 0002. It delegates lifecycle/dispatch; it does not reimplement them and touches no private manager attributes. |
| NanoCA fixture (`nanoca/channels/fixture/*`) | `ChannelPlugin(factory=...)`, `ChannelRuntimeContext.services`, `BaseChannel` | Yes. |

No component uses `monkeypatch`, `sys.modules` manipulation, fake `nanobot.*`
package paths, private manager state (`_channel_owners`, `_channel_runtime_specs`,
`_channel_tasks`, `_channel_errors`), or private methods (`_build_channel`,
`_init_channels`, `_start_channel`, `_stop_channel`). The shim module is guarded
by a static AST test (`test_shim_uses_only_public_surface_without_monkeypatching`).

Note: the probe itself *reads* private-ish source text and inspects ASTs for
evidence (gateway/manager source, `entry_points` usage). That is read-only
analysis of the installed wheel, not a runtime dependency.

### 7.2 Residual limits (scope gaps, not private API dependencies)

1. **Gateway does not pass `runtime_services`.** Patch 0002 adds the parameter
   to `ChannelManager`, but the upstream gateway still calls `ChannelManager(...)`
   without it (`gateway_injection_hook` FAIL; post-patch evidence:
   `channel_manager_injection_kwargs=[]`, `run_claimed_gateway_injection_parameters=[]`,
   call at `gateway_runtime.py:794`). A channel loaded by the *upstream gateway*
   therefore receives `context.services == {}`. NanoCA's fixture factory falls
   back to `PassthroughExecutor` in that case. NanoCA's own `ChannelRuntime`
   constructs `ChannelManager(runtime_services=...)` and is where the executor is
   injected for Stage A runtime/tests. If gateway-hosted executor injection is
   required later, it needs either an upstream gateway change or a NanoCA-owned
   gateway composition; this is outside the minimal patch scope agreed in the
   contract and is recorded here as an open item, not hidden. The probe reports
   it honestly (gateway hook FAIL on both runs; derived gateway path PASS only
   for channel loading).
2. **No channel injection/registration hook in the gateway.** Still absent after
   the patch. External channels load only via the `nanobot.channels` entry point
   group (normal config activation). This is why the shim remains insufficient
   and why NanoCA's fixture is packaged as a real distribution with an entry
   point.
3. **Entry-point import is a trust boundary.** `discover_plugins()` imports the
   descriptor module of every installed `nanobot.channels` entry point (during
   CLI/plugins/gateway discovery). Out-of-tree descriptor modules should stay
   dependency-free like built-in `manifest.py` files; an installed third-party
   package is trusted code. The patch validates the resolved object/name and
   warns+skips invalid entries rather than crashing.
4. **`manager.channels` injection is a public attribute, not a documented
   extension contract.** It works and is used by upstream tests, but the shim
   path remains a POC: it bypasses config activation, settings, and dependency
   checks. Production integration does not use it.
5. **`_build_channel` is private.** It is kept backwards compatible for upstream
   tests (`plugin=None` preserves existing behavior), but NanoCA does not call
   it; it uses `ChannelManager`'s public constructor/config path.
6. **Patch surface is intentionally small but internal.** `0001`/`0002` touch
   `registry.py`, `plugin.py`, `manager.py`, `channels/__init__.py` and add
   `channels/context.py`. Upstream refactors of these internals may require
   rebasing; the probe checks are the early-warning gate (section 8).

---

## 8. Upgrade implications

1. **Pin stays exact and local.** `nanobot-ai==0.5.0+nanoca.1` must never fall
   back to the public `0.5.0`; the probe records `distribution_version` and
   `shadowed_by_source_checkout`, and `env.txt` records the installed wheel
   sha256. `verify-pin`/lock checks (lead/patch-builder) guard patch/wheel/license
   hashes.
2. **On a new upstream release:** fetch the new pinned commit; re-apply the
   generic patch series (or drop individual patches if upstream ships
   equivalent functionality); build a new local wheel with a new `+nanoca.N`
   version; update `upstream/nanobot.lock`, the pin, and the probe's
   `--expect patched` verdicts/tests if the local version changes.
3. **If upstream ships the extension points:** the patch can be retired. Prove it
   with section 6's criteria in a clean venv against the public release. The
   probe's `ZERO_PATCH_POSSIBLE` then becomes `true`, and NanoCA can pin the
   public version. `PATCH_PRESENT` alone is not enough; `RUNTIME_LOADING` and
   the version check are required.
4. **If upstream does not:** rebase `0001`/`0002`/`0003`. Expect conflicts in
   `nanobot/channels/registry.py` (entry-point merge), `plugin.py` (fields /
   `load_channel_factory` / package target validation), `manager.py`
   (`__init__` parameter, `_build_channel`/`_configure_channel`, factory build
   path, `_init_channels`/`apply_channel_feature_action` plugin pass-through),
   and `channels/__init__.py` (lazy export). Keep the additions generic; no
   SBI/CA names go upstream.
5. **Re-run the evidence gate on every upgrade:**
   - baseline probe against the public upstream release (if still unpatched) using
     `probe\baseline\run-baseline.ps1` (update the expected version/verdicts as
     appropriate);
   - post-patch probe against the new patched wheel + NanoCA using
     `probe\postpatch\run-postpatch.ps1`;
   - `pytest tests/test_integration_path.py` plus the rest of the NanoCA suite;
   - upstream regression tests for `registry`/`manager`/`plugin` and the patch's
     own tests (patch-builder/lead);
   - `nanobot plugins list` / gateway smoke (verification matrix).
6. **Compatibility boundary to watch:** entry-point group `nanobot.channels`;
   `ChannelPlugin` + trailing `factory` field; `load_channel_factory()`;
   `ChannelRuntimeContext` fields (`config`, `bus`, `channel_config`,
   `channel_name`, `runtime_name`, `network`, `services`); factory signature
   `factory(context) -> BaseChannel` with `channel.name == plugin.name`;
   `ChannelManager(runtime_services=...)` copy-on-construct and
   `context.services` read-only mapping; built-in precedence on name collision;
   `enabled_names` filtering; `--expect patched` semantics tied to the local
   version. If upstream changes any of these, update the probe's DI/runtime
   checks and the patch together.
7. **Gateway `runtime_services` gap:** if upstream later passes host services
   through the gateway (or adds an injection hook), revisit `SHIM_SUFFICIENT` and
   the residual in section 7.2; until then, NanoCA's `ChannelRuntime` is the
   injection point and the gateway path injects no executor (fixture falls back
   to passthrough).
8. **Windows vs Linux:** this evidence was captured on Windows 11 with CPython
   3.12.13. WSL/Linux runs are part of the broader verification matrix and were
   not executed by probe-analyst (`NOT_RUN` here); the probe/shim use portable
   stdlib + public Python API and are expected to behave the same, but that
   must be demonstrated by the matrix, not assumed.

---

## 9. Limitations of this report / NOT_RUN items

- **Full `nanobot gateway` process start:** NOT_RUN in the probe. The gateway
  evidence is static inspection (`gateway_runtime.py:794`, `_run_claimed_gateway`
  parameters) plus the derived `gateway_external_channel_path` check (manager
  auto-load). A full gateway run belongs to the verification matrix. The derived
  check records `full_gateway_process_started=false`.
- **CLI discovery surfaces:** `nanobot plugins list` WAS executed in the
  post-patch venv (`postpatch\nanobot-plugins-list.log`: `nanoca_fixture` listed
  as a channel, exit code 0). `nanobot channels status`, `channels login`,
  onboarding and WebUI feature discovery were NOT_RUN by probe-analyst; they
  consume the same registry (`discovery_consumers_static`) and are covered by
  the verification matrix.
- **Future upstream zero-patch:** NOT_RUN against a real release; only the
  verdict logic is unit-tested synthetically.
- **Patch apply / wheel build / upstream regression tests:** NOT_RUN by
  probe-analyst (patch-builder/lead ownership; logs under
  `$BUILD_ROOT\logs\`). Patch hashes vs lock and
  the installed wheel hash were independently verified. Lead reported 47 passed
  for the full repo test suite in the prebuild venv (current gate suite: 51 passed;
  see `docs/verification/stage-a.md`); probe-analyst independently
  ran `tests/test_integration_path.py`: 14 passed.
- **WSL/Linux probe runs:** NOT_RUN by probe-analyst (Windows only). The final verification
  gate later executed `nanoca probe` on Linux (WSL2) and reproduced the same post-patch
  verdicts (11 PASS / 2 FAIL); see `docs/verification/stage-a.md` and
  `docs/verification/linux/probe-final.json`.
- **Stage A scope:** no SBI HTTP/2, multipart/N1/N2 parsing, CA SKILL resolver,
  ca-runtime-next, Owner calls, source trimming or releases were exercised or
  implemented here.

---

## 10. Evidence artifacts and reproduction

### 10.1 Baseline (public `nanobot-ai==0.5.0`, clean venv)

Directory: `$EVIDENCE_ROOT\probe\baseline\`

| Artifact | Purpose |
| --- | --- |
| `probe-baseline.json` | Full probe report (13 checks, evidence, verdicts); sha256 recorded in `env.txt` (`3C3425D7...`) |
| `stdout.log` / `stderr.log` | Raw probe stdout (human summary) / stderr (nanobot loguru channel lifecycle logs only) |
| `env.txt` | Host/venv/repo commit, probe/shim hashes, installed versions, JSON hash |
| `commands.txt` | Exact commands + observed results; reproducibility record |
| `run-baseline.ps1` | Re-runnable script: uv venv, `nanobot-ai==0.5.0` install, probe, hashes |
| `baseline-summary.txt` | Compact verdict summary |
| `pip-show.txt`, `pip-freeze.txt`, `pip-install.log`, `venv-create.log` | Baseline environment provenance |
| `probe-exit-code.txt` | `exit_code: 0` (`--expect baseline` OK) |

Run: `powershell -NoProfile -ExecutionPolicy Bypass -File "...\probe\baseline\run-baseline.ps1"`

### 10.2 Post-patch (`nanobot-ai==0.5.0+nanoca.1` + `nanoca==0.1.0` editable)

Directory: `$EVIDENCE_ROOT\probe\postpatch\`

| Artifact | Purpose |
| --- | --- |
| `probe-postpatch.json` | Full probe report (13 checks, evidence, verdicts); sha256 recorded in `env.txt` (`E93A0938...`) |
| `stdout.log` / `stderr.log` | Raw probe stdout / stderr (loguru channel lifecycle logs only) |
| `env.txt` | Venv path, installed versions, wheel path + sha256, probe/shim/JSON hashes |
| `commands.txt` | Exact commands + observed results |
| `run-postpatch.ps1` | Re-runnable script: venv checks, probe (`--expect patched`), pytest, hashes |
| `installed-facts.txt`, `installed_facts.py`, `version_check.py` | Installed distributions + `nanobot.channels` entry points as seen by the venv (`nanoca_fixture = nanoca.channels.fixture.plugin:PLUGIN`) |
| `pytest-integration-path.log`, `pytest-exit-code.txt` | `pytest tests/test_integration_path.py -q` -> 14 passed (exit 0) |
| `nanobot-plugins-list.log`, `nanobot-plugins-list.stderr.log`, `nanobot-plugins-list.exit-code.txt` | Supplementary CLI discovery evidence: `nanobot plugins list` exit 0, `nanoca_fixture | channel | no` listed |
| `run-cli-plugins-list.ps1` | Re-runnable script for the CLI discovery evidence (scratch HOME/--config) |
| `postpatch-summary.txt` | Compact verdict summary |
| `probe-exit-code.txt` | `exit_code: 0` (`--expect patched` OK) |

Run: `powershell -NoProfile -ExecutionPolicy Bypass -File "...\probe\postpatch\run-postpatch.ps1"`

### 10.3 In-repo deliverables

- `nanoca/adapters/probe.py` - static+dynamic capability probe; `run_probe()` -> JSON-serializable dict, `write_report(report, path)`, CLI `python -m nanoca.adapters.probe`; verdicts `PUBLIC_EXTENSION`, `EXTERNAL_CHANNEL_DISCOVERY`, `DI_CONTRACT`, `RUNTIME_LOADING`, `SHIM_PARTIAL_CAPABILITY`, `SHIM_SUFFICIENT`, `PATCH_PRESENT`, `PATCH_REQUIRED`, `ZERO_PATCH_POSSIBLE`; `--expect baseline|patched`.
- `nanoca/adapters/shim.py` - public-API-only local shim POC (`ShimChannel`, `ShimExecutor`, `PassthroughShimExecutor`, `build_shim_channel`, `build_shim_manager`, `register_channel`, `shim_channel_discovered`, `upstream_manager_autoloads`, `SHIM_CAPABILITIES`, `SHIM_LIMITATIONS`); no monkeypatch/fake paths.
- `tests/test_integration_path.py` - 14 tests in the post-patch environment: probe structure/verdicts/check evidence, temp entry-point cleanup, real `nanoca_fixture` entry point discovery, baseline/patched synthetic verdict derivation (baseline expectations live here + in this document, not as failing tests), JSON round-trip, CLI module contract, summary formatting, shim constructor injection/lifecycle/transform executor, shim non-discoverability, static public-surface guard.
- `docs/integration-path-analysis.md` - this report.

### 10.4 Quick reproduction summary

```powershell
# Baseline (public unpatched 0.5.0; clean venv)
powershell -NoProfile -ExecutionPolicy Bypass -File "$EVIDENCE_ROOT\probe\baseline\run-baseline.ps1"

# Post-patch (patched wheel + NanoCA; lead-prebuild venv by default)
powershell -NoProfile -ExecutionPolicy Bypass -File "$EVIDENCE_ROOT\probe\postpatch\run-postpatch.ps1"

# Direct probe in the post-patch venv
Set-Location "$WORKSPACE"
& "$EVIDENCE_ROOT\lead-prebuild\venv\Scripts\python.exe" `
  -m nanoca.adapters.probe --label postpatch --expect patched `
  --json "$EVIDENCE_ROOT\probe\postpatch\probe-postpatch.json"

# Supplementary CLI discovery evidence (post-patch venv)
powershell -NoProfile -ExecutionPolicy Bypass -File "$EVIDENCE_ROOT\probe\postpatch\run-cli-plugins-list.ps1"
```
