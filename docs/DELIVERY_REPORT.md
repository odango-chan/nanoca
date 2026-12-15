# NanoCA Stage A — Out-of-tree Adapter Correction: Delivery Report

**Repository:** `odango-chan/nanoca` — target branch `main`
**Working branch:** `stage-a/out-of-tree-adapter`
**Base:** `origin/main` = `8c5977adba97f01c64cd9fefb64fb119a265615a` (PR #1 merge commit; PR #1 history preserved, no rewrite, no force-push)
**Commits on this branch:**
- `481df3503` — `refactor(nanoca): remove tracked Nanobot upstream source for out-of-tree Stage A`
- `f38cbdb4b` — `feat(nanoca): out-of-tree adapter, pinned upstream lock, minimal generic patches`
- `d3caa4dc8` — `fix(nanoca): pin LF for retained license/provenance files and hash canonical blobs`
- plus a documentation/verification commit adding this report and `docs/verification/`
**Status:** Stage A implemented and verified on Windows 11 and Linux (WSL2 Ubuntu 26.04). Draft PR, OPEN, awaiting Owner independent acceptance. **Not merged, not marked Ready, not tagged, not released.**
**Phase B:** `NOT_RUN` (no SBI business code exists in this change).

---

## 1. What this change does

NanoCA was in a source-level Nanobot import shape (the full Nanobot v0.5.0 source tree and
history were merged into the repository by PR #1). This change corrects it to an
**out-of-tree Adapter** distribution:

- The tracked Nanobot source tree is removed from the working tree (PR #1's Git history is
  untouched). Only NanoCA-owned code, the upstream pin, the adapter/shim, a minimal generic
  patch set, tests and tooling remain. `LICENSE`, `THIRD_PARTY_NOTICES.md` and the archived
  upstream README are retained for provenance/licensing.
- NanoCA depends on the exact patched distribution `nanobot-ai==0.5.0+nanoca.1`, built from
  the pinned upstream commit `55265dcede0f97d79f2c68ad61aaa6164d4fe9b3` (tag `v0.5.0`) plus
  three minimal, generic upstream patches. Upstream source is never copied into this
  repository and is materialized only in temporary directories outside it during builds.
- NanoCA owns a small external-channel fixture (`nanoca_fixture`), an executor dependency
  injection contract, a public-API local shim/adapter layer, a thin `ChannelManager`
  runtime wrapper, lock/pin verification and an integration-path probe.
- The integration path was decided by executed evidence, following ca-nanobot ADR-0001:
  `public extension → local shim → minimal patch` (zero-patch preferred).

## 2. Required answers

### 2.1 Which integration path was finally adopted?

**Minimal generic upstream patch**: external channel **entry-point discovery** (group
`nanobot.channels`) plus a **generic channel factory / `ChannelRuntimeContext` /
`runtime_services`** contract, so an out-of-tree distribution can declare a `ChannelPlugin`
and have the Nanobot runtime construct it with host-injected dependencies. NanoCA itself is
an ordinary out-of-tree distribution with a `ChannelPlugin` factory; its `ChannelRuntime`
wrapper passes an executor through `runtime_services` and delegates lifecycle/dispatch to
the upstream `ChannelManager`.

Evidence: post-patch/final probe verdicts `EXTERNAL_CHANNEL_DISCOVERY=true`,
`DI_CONTRACT=true`, `RUNTIME_LOADING=true`, `PATCH_PRESENT=true`, `PATCH_REQUIRED=false`;
`nanoca_fixture` is discovered by `discover_plugins()`, listed by `nanobot plugins list`,
auto-loaded by `ChannelManager` from config, and receives a factory context with injected
services. See [integration-path-analysis.md](integration-path-analysis.md) and
[verification/stage-a.md](verification/stage-a.md#6-integration-path-probe-baseline-vs-post-patch).

### 2.2 Why do the other two paths not apply?

**Public extension alone — insufficient on unpatched v0.5.0.**

- The installed `nanobot/channels/registry.py` scans only in-tree packages under
  `nanobot/channels/<name>/manifest.py` via `pkgutil`; it has no channel `entry_points`
  support (while tools already use `entry_points(group="nanobot.tools")`).
- There is no factory / runtime-context / runtime-services contract: `ChannelPlugin` has no
  `factory`, `ChannelRuntimeContext` does not exist, and `ChannelManager.__init__` has no
  injection parameter.
- `ChannelManager._init_channels` always discovers built-ins and constructs
  `cls(section, bus, **kwargs)`; the upstream gateway
  (`nanobot/cli/gateway_runtime.py`) constructs `ChannelManager` directly and exposes no
  channel registration/injection hook.
- Baseline probe (clean public `nanobot-ai==0.5.0`): `EXTERNAL_CHANNEL_DISCOVERY=false`,
  `DI_CONTRACT=false`, `RUNTIME_LOADING=false`, `PATCH_REQUIRED=true` (6 PASS / 7 FAIL).
  A temporary external entry point is visible to `importlib.metadata` but is not discovered
  by `discover_plugins()`.

**Local shim alone — partial, not sufficient for runtime integration.**

The shim (`nanoca/adapters/shim.py`, public API only, no monkeypatching, no fake
`nanobot.*` package path) does prove: constructor injection of an executor; inbound
handling; registration into the public `manager.channels` mapping; lifecycle
(`start_all`/`stop_all`) and outbound dispatch through the upstream `ChannelManager`
(`SHIM_PARTIAL_CAPABILITY=true` on both baseline and post-patch).

It cannot make the upstream runtime discover or auto-load the external channel, cannot
participate in plug-in/config/CLI/onboarding/WebUI discovery, and cannot be loaded by the
upstream gateway without monkeypatching, faking package paths, or duplicating gateway
internals — all forbidden. `SHIM_SUFFICIENT=false` in both runs (`shim_discoverable_by_upstream`
FAILs). A shim-only integration would require NanoCA to own a launcher and channel loading
itself. It is therefore retained only as a POC/adaptation layer, not as the runtime loading
path.

### 2.3 What patches were actually added?

Three patches under `patches/nanobot/` (apply order in `patches/nanobot/series`; SHA-256
recorded in [`upstream/nanobot.lock`](../upstream/nanobot.lock)):

| # | File | SHA-256 | What it adds |
| --- | --- | --- | --- |
| 1 | `0001-channel-entry-point-discovery.patch` | `91f2ad33038bbdbb849d094ba5c6bc751ba100169030651a2ec5d0dde75644e3` | `nanobot/channels/registry.py`: discovery of external `ChannelPlugin` instances from Python entry points in group `nanobot.channels`, merged with built-in discovery. Built-ins win name collisions (warn + skip); invalid entry points warn + skip; `enabled_names` filters entry-point loading; shared test isolation fixture in `conftest.py`; upstream tests `tests/channels/test_channel_entry_points.py`. |
| 2 | `0002-channel-factory-runtime-context.patch` | `e795dcbd1cf07e3c3b74cdc51df895d5d899a47845bace14fa674ee0cf8c4378` | New `nanobot/channels/context.py` with frozen `ChannelRuntimeContext` (`config`, `bus`, `channel_config`, `channel_name`, `runtime_name`, `network`, `services`), lazily exported from `nanobot.channels`; `ChannelPlugin.factory` + `load_channel_factory()` + in-package target validation; `ChannelManager(runtime_services=...)` (copy-on-construct, exposed only as a read-only `MappingProxyType` via `context.services`); factory-built channel path with result/name validation, preserving built-in/WebSocket/settings/progress behavior and the backwards-compatible `_build_channel(cls, section, *, runtime_name=None, plugin=None)` signature; `_init_channels` and `apply_channel_feature_action` pass `plugin=plugin`; upstream tests `tests/channels/test_channel_factory.py`. |
| 3 | `0003-channel-extension-docs.patch` | `073d30a065d4cc3b969082172a68956645806e984f07a3f84a6ace76beb8ed96` | Generic `docs/channel-package-guide.md` section on out-of-tree channel packages via entry points and factories. No Connection Agent semantics. |

Generic-only checks: no `SBI`, `nanoca`, `ConnectionAgent`, or `executor` terms appear in
the patched upstream source or tests (the patch test uses a neutral service key `marker`).
`runtime_services` is an untyped host mapping that upstream never interprets; the factory
and context contain only generic runtime data. Upstream tests for the new extension points
and the channel/manager regression suite were executed (see §4).

### 2.4 If there is no patch, how would zero-patch be proven?

Zero-patch is **not claimed** at this pin. It would be proven only if an **unmodified
public upstream release** natively provides equivalent generic extension points and a clean
environment demonstrates all of:

1. `discover_plugins()` discovers a real external entry point in group `nanobot.channels`;
2. factory + `ChannelRuntimeContext` + `runtime_services` exist and resolve;
3. a fresh `ChannelManager` auto-loads an external config-enabled channel and the factory
   receives injected services;
4. derived gateway path passes (gateway → manager → discovery → auto-load);
5. installed distribution version has **no local `+...` segment** (a public release);
6. probe verdicts: `EXTERNAL_CHANNEL_DISCOVERY=true`, `DI_CONTRACT=true`,
   `RUNTIME_LOADING=true`, `PATCH_PRESENT=true`, `PATCH_REQUIRED=false`,
   `ZERO_PATCH_POSSIBLE=true`.

Current state: baseline public `0.5.0` fails 1–4 (`PATCH_REQUIRED=true`); the locally
patched `0.5.0+nanoca.1` passes 1–4 but has a local version segment, so
`ZERO_PATCH_POSSIBLE=false` by definition. The verdict logic for a future public release is
unit-tested with a synthetic `0.6.0` release. The full criteria and procedure are in
[integration-path-analysis.md §6](integration-path-analysis.md#6-what-would-prove-a-zero-patch-path).

### 2.5 What are the concrete steps when upgrading Nanobot upstream?

Summarized here; the full runbook is [upgrade-upstream.md](upgrade-upstream.md):

1. Pick an exact upstream tag and verify `git ls-remote --tags` resolves it to the full
   commit SHA; never follow floating `main`.
2. Update `upstream/nanobot.lock` (`[upstream]` tag/commit/version, `[build].local_version`
   with a new unique `+nanoca.N`, patch entries/order, license hashes if changed) and the
   exact requirement in `pyproject.toml` (`nanobot-ai==<local_version>`).
3. `scripts/fetch-upstream.{ps1,sh}` materializes the pinned commit into a temp directory
   outside the repo and verifies HEAD and tag.
4. `scripts/build-upstream-wheel.{ps1,sh}` applies `patches/nanobot/series` with
   `git apply --check` then `git apply`, fails on any mismatch, rewrites the temporary
   `pyproject.toml` version to the lock's local version, builds with
   `NANOBOT_SKIP_WEBUI_BUILD=1`, verifies wheel filename/METADATA version, and writes a
   manifest plus logs. If a patch conflicts, rebase it against the new pinned revision and
   update its SHA-256 in the lock.
5. Prefer retiring patches: if upstream ships equivalent generic extension points, delete
   the corresponding patch files, set `[integration].mode` to `public-extension` (or
   `local-shim`), pin the public distribution, and prove zero-patch with the criteria above.
6. Run `scripts/verify.{ps1,sh}` on Windows and Linux, refresh
   `docs/integration-path-analysis.md` and `docs/verification/stage-a.md` (commands, env,
   exit codes, counts, SKIPPED/NOT_RUN, hashes), plus baseline/post-patch probe evidence.

### 2.6 Are there unresolved private API dependencies?

**No unresolved private API dependency exists in NanoCA's production/runtime paths.**
NanoCA code uses public/declared surfaces only: `BaseChannel`, `ChannelPlugin`,
`ChannelRuntimeContext`, `ChannelManager` (public constructor/config/lifecycle methods),
`MessageBus`/`OutboundMessage`, `Config`, and the `nanobot.channels` entry-point group. It
does not monkeypatch, does not fake `nanobot.*` package paths, does not copy upstream
modules, does not mutate `site-packages`, and does not reach into private manager state or
private methods. The shim is guarded by an AST-based test for public-surface-only usage.

Residual limits / scope gaps (recorded, not hidden):

1. **Gateway does not pass `runtime_services`** — patch `0002` adds the parameter to
   `ChannelManager`, but the upstream gateway still constructs `ChannelManager(...)` without
   it. A channel loaded by the *upstream gateway* therefore gets an empty `services`
   mapping; the fixture factory falls back to `PassthroughExecutor`. NanoCA's own
   `ChannelRuntime` is the controlled injection point for Stage A. If gateway-hosted
   executor injection is required later, it needs a further upstream gateway hook or a
   NanoCA-owned gateway composition (Stage B decision, not silently assumed).
2. **Shim `manager.channels` injection** is a public attribute, not a documented extension
   contract; it is used only in the POC and is not used by production integration.
3. **Patch surface is internal** (`registry.py`, `plugin.py`, `manager.py`,
   `channels/__init__.py`, new `context.py`). Upstream refactors may require rebasing; the
   exact pin, lock SHA-256s, probe and upstream tests are the early-warning gate.
4. The probe reads installed source/AST for evidence; that is read-only analysis, not a
   runtime dependency. `_build_channel` remains compatible for upstream tests; NanoCA does
   not call it.

## 3. Repository structure (after this change)

```text
nanoca/
  README.md                      corrected entry point (out-of-tree architecture)
  pyproject.toml                 nanoca 0.1.0; nanobot-ai==0.5.0+nanoca.1; entry point nanoca_fixture
  LICENSE, THIRD_PARTY_NOTICES.md retained upstream MIT/notices (byte-identical to LF blobs)
  upstream/nanobot.lock          single pin authority (TOML; patch SHA-256s, local version, license hashes)
  patches/nanobot/               0001, 0002, 0003 + series (minimal generic extension points)
  nanoca/
    __init__.py, version.py, cli.py
    channels/fixture/            external channel fixture: plugin.py, factory.py, runtime.py, config.py
    adapters/                    executor.py (DI contract), upstream.py (public-API shim), probe.py, shim.py
    bootstrap/                   lock.py, verify.py (pin/patch/license/boundary checks)
    runtime/                     channel_runtime.py (thin ChannelManager lifecycle wrapper)
  scripts/                       fetch-upstream, build-upstream-wheel, verify (lock-driven, ps1 + sh; verify.py core)
  tests/                         47 tests: fixture discovery/runtime, executor DI, built-in regression, probe/shim, lock/pin
  docs/                          integration-path-analysis.md, upgrade-upstream.md, DELIVERY_REPORT.md,
                                 verification/ (stage-a.md + raw logs + probe/build evidence), upstream/ (archived README)
  .gitattributes                 LF policy: *.patch raw, *.sh/series/lock/*.md/license LF, *.ps1 CRLF
```

No Nanobot source tree, no Git submodule, and no copied upstream module is present. The
`upstream/nanobot.lock` records the repository, tag, full SHA, distribution version,
integration mode, patch set/order/SHA-256, local version/wheel name, license hashes and
provenance README hash.

## 4. Verification summary

Full record, raw logs, commands, environments, exit codes, test counts and artifact hashes:
[`docs/verification/stage-a.md`](verification/stage-a.md).

| Item | Windows 11 | Linux (WSL2 Ubuntu 26.04) |
| --- | --- | --- |
| Verified commit | `d3caa4d` (clean) | `d3caa4d` (clean clone) |
| Gate result | PASS, exit 0, 19/19 steps | PASS, exit 0, 19/19 steps |
| Patched wheel SHA-256 | `746a9c2f077dbac1d65067eeed2e3df411ad977381231bba8c561f035c159960` | `b529aedcc8238ecfc9040e84fcc89d7d6da9720178977d9aca8041e4b521b968` |
| Patch apply check/apply | 0/0 for all 3; SHA-256 = lock | 0/0 for all 3; SHA-256 = lock |
| `nanoca verify-pin` | PASS 12/12 | PASS 12/12 |
| NanoCA tests | 47 passed, 0 skipped | 47 passed, 0 skipped |
| Upstream channel regression | 108 passed, 0 skipped | 108 passed, 0 skipped |
| `nanobot plugins list` | `nanoca_fixture` + built-ins | `nanoca_fixture` + built-ins |
| Probe (baseline → final) | 6 PASS/7 FAIL → 11 PASS/2 FAIL | 11 PASS/2 FAIL |

Supplementary patch-builder evidence: full `tests/channels` on a fresh patched checkout →
**233 passed**, 0 failed; targeted 3 files → 53 passed; `ruff check` clean; negative guards
(PENDING/mismatched patch SHA, public version fallback) refused; clean-venv generic
entry-point smoke passed. See [`docs/verification/patch-builder/`](verification/patch-builder/).

A cross-platform issue found and fixed during verification: Git for Windows
`core.autocrlf=true` had checked `LICENSE`, `THIRD_PARTY_NOTICES.md` and the archived
README out as CRLF, so the lock initially recorded CRLF hashes and the first Linux gate run
failed `license.retained`. Commit `d3caa4d` pins those files (and docs/scripts/lock/series)
to LF while keeping `*.patch` raw for hash/`git apply` integrity; both gates were re-run
from that commit and pass. Fresh Windows and Linux clones now agree on all pinned bytes.

## 5. Scope and prohibited-action compliance

| Prohibition | Status |
| --- | --- |
| Real SBI HTTP/2 business | Not implemented (`NOT_RUN`); fixture is network-free, Stage A only |
| Multipart / N1 / N2 parsing | Not implemented |
| CA SKILL Resolver | Not implemented |
| `ca-runtime-next` integration | Not implemented |
| Owner call | Not implemented |
| Source trimming | Not performed (upstream source removed from working tree as required by A1; no trimming of upstream code) |
| Delete old repositories / modify old repo `main` | Not performed; only `odango-chan/nanoca` branch `stage-a/out-of-tree-adapter` was changed |
| Merge PR / mark Ready / tag / publish / change visibility | Not performed; PR is Draft/OPEN |
| Source copy / submodule / runtime site-packages mutation / monkeypatch / fake package path / long-lived fork | Not present; verified by tests and `verify-pin` |
| History rewrite / force-push | Not performed; branch is three commits ahead of `origin/main` `8c5977a` with PR #1 history preserved |

## 6. Known limitations and residual risks

- Full `nanobot gateway` process startup with a real model/provider was **NOT_RUN**;
  gateway loading evidence is a derived composition check plus executed `ChannelManager`
  auto-load and `nanobot plugins list`. See verification `NOT_RUN` table.
- `nanobot channels status/login`, onboarding and WebUI channel features were **NOT_RUN**;
  they consume the same registry that `discover_plugins()` now serves.
- Gateway-hosted `runtime_services` injection is not available (see §2.6); NanoCA's
  `ChannelRuntime` is the injection point.
- Linux wheel hashes differed between independent builds; Windows builds were
  byte-identical. Source inputs are pinned by commit + patch SHA-256; the tested wheel's
  SHA-256 is recorded per run.
- Patch tests use test-only monkeypatching of internal registry names; production code does
  not.
- `PUBLIC_EXTENSION=true` in probe verdicts is a surface-import indicator; sufficiency is
  represented by `EXTERNAL_CHANNEL_DISCOVERY`/`DI_CONTRACT`/`RUNTIME_LOADING` and
  `ZERO_PATCH_POSSIBLE`.

## 7. Owner acceptance checklist

- [ ] Branch `stage-a/out-of-tree-adapter` is based on `origin/main` `8c5977a`; PR #1 history intact.
- [ ] Nanobot source removed from working tree; `LICENSE`, `THIRD_PARTY_NOTICES.md`, archived README retained.
- [ ] `upstream/nanobot.lock` records repo/tag/full SHA/distribution/version/mode/patch order+SHA-256/local version/license hashes.
- [ ] Patch set is generic only; no SBI/CA semantics; upstream tests + regression pass (108 in gate; 233 full channels in supplementary evidence).
- [ ] External channel fixture discovered through `nanobot.channels` entry point; factory/context/runtime-services DI verified; lifecycle via `ChannelManager`.
- [ ] `nanobot-ai==0.5.0+nanoca.1` exact dependency enforced; verify-pin fails closed on version mismatch/fallback.
- [ ] Windows + Linux verification records complete with raw logs, exit codes, counts, SKIPPED/NOT_RUN and artifact SHA-256.
- [ ] No merge/Ready/tag/release; PR remains Draft/OPEN for independent acceptance.

## 8. Introduction and reproduction

Start with [README.md](../README.md). Build/verify:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build-upstream-wheel.ps1
powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
```

```sh
sh scripts/build-upstream-wheel.sh
sh scripts/verify.sh
```

Integration evidence: [integration-path-analysis.md](integration-path-analysis.md).
Verification record: [verification/stage-a.md](verification/stage-a.md).
Upgrade runbook: [upgrade-upstream.md](upgrade-upstream.md).

[![](https://img.shields.io/badge/powered_by-dsh-4D6BFE?style=flat-square&logo=deepseek&logoColor=white)](https://github.com/deepseek-ai/deepseek-harness)
