# NanoCA

NanoCA (Connection Agent) is built out-of-tree on top of the pinned
[HKUDS/Nanobot](https://github.com/HKUDS/nanobot) distribution. The repository
does not vendor Nanobot source. It maintains the upstream pin, the minimum
generic extension patches, NanoCA product code, and reproducible verification.

## Current stage

- **Stage A — accepted and merged.** PR #2 established that the pinned Nanobot
  host can discover an external channel package and construct it through a
  generic factory/runtime-services contract.
- **Stage A Cleanup — this branch.** The current work separates the NanoCA
  product wheel from Stage A fixtures, probes, shims, CLI and test support.
  The cleanup is a separate Draft PR; it does not rewrite or revert PR #2.
- **Stage B — NOT_RUN.** No production SBI Channel, Gateway runtime-services
  injection, CA Procedure Runtime, CA Tool integration or Owner invocation is
  implemented by this cleanup.

A successful native `ChannelManager(runtime_services=...)` test is not evidence
that `nanobot gateway` injects those services. A full Gateway process run and
Gateway-hosted injection remain NOT_RUN and are Stage B work.

## Repository boundaries

```text
nanoca/
  __init__.py
  version.py

tests/
  support/
    channel_manager.py       # test coordination around native ChannelManager
    executor.py              # test-facing re-export of the fixture contract
    upstream.py              # test-only public Nanobot API import shim
  fixtures/
    nanoca-fixture/
      pyproject.toml          # independent, test-only distribution
      nanoca_fixture/
        plugin.py
        factory.py
        runtime.py
        config.py
        executor.py

tools/
  stage-a/
    nanoca_stage_a/
      cli.py
      lock.py
      verify.py
      probe.py
      shim.py

scripts/
  fetch-upstream.*
  build-upstream-wheel.*
  verify.*

patches/
  nanobot/
    0001-channel-entry-point-discovery.patch
    0002-channel-factory-runtime-context.patch
    series

upstream/
  nanobot.lock
```

The NanoCA product wheel contains only `nanoca/__init__.py` and
`nanoca/version.py`. It does not publish a `nanoca` console script or a
`nanobot.channels` fixture entry point. The Stage A fixture is built and
installed as a separate `nanoca-fixture` distribution only for verification;
it is not the NanoCA product channel and is not a production release.

Stage A validation tools live under `tools/stage-a/`; test-only helpers live
under `tests/support/`. Neither location is included in the NanoCA product
wheel. The old `ChannelRuntime` wrapper is removed: tests exercise the native
Nanobot `ChannelManager` directly, including the actual
`ChannelManager(runtime_services=...)` factory-injection path.

## Upstream pin and patches

| Field | Value |
| --- | --- |
| Upstream repository | `https://github.com/HKUDS/nanobot` |
| Release tag | `v0.5.0` |
| Commit | `55265dcede0f97d79f2c68ad61aaa6164d4fe9b3` |
| Python distribution | `nanobot-ai` |
| Public upstream version | `0.5.0` |
| Patched local version | `0.5.0+nanoca.2` |
| Integration mode | `minimal-patch` |
| Patch series | `patches/nanobot/series` |
| Lock authority | `upstream/nanobot.lock` |

The two retained patches are:

1. `0001-channel-entry-point-discovery.patch` — generic external channel
   discovery through the `nanobot.channels` entry-point group.
2. `0002-channel-factory-runtime-context.patch` — generic
   `ChannelPlugin.factory`, `ChannelRuntimeContext` and
   `ChannelManager(runtime_services=...)` support.

The generic out-of-tree channel package guide is retained in
`docs/upstream/channel-package-guide.md`. Patch 0003 was documentation-only
and is removed by this cleanup. The package
version advances from `0.5.0+nanoca.1` to `0.5.0+nanoca.2` because the rebuilt
upstream wheel has different contents. The lock, patch series, patch hashes,
wheel filename and generated build manifest are checked together by the gate.

## Build and verify

Requirements: Python 3.11+, the exact locked `uv` version and Git. The
build/verification toolchain is pinned in `upstream/nanobot.lock`.

PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/fetch-upstream.ps1
powershell -ExecutionPolicy Bypass -File scripts/build-upstream-wheel.ps1
powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
```

POSIX:

```sh
sh scripts/fetch-upstream.sh
sh scripts/build-upstream-wheel.sh
sh scripts/verify.sh
```

The verification gate builds three separate wheels: the patched upstream
`nanobot-ai` wheel, the NanoCA product wheel and the test-only
`nanoca-fixture` wheel. It installs them into a clean environment and checks:

- exact upstream pin, patch series and patch SHA-256 values;
- upstream build manifest and locked toolchain;
- NanoCA product wheel contents (only the two product package modules);
- fixture wheel contents and its independent `nanobot.channels` entry point;
- `nanobot plugins list` discovery and the native ChannelManager factory /
  runtime-services injection contract;
- NanoCA tests, upstream channel regression tests and public-path hygiene.

The engineering-only CLI is not installed as a product command. Run it from a
checkout with:

```text
python tools/stage-a/nanoca_stage_a/cli.py version
python tools/stage-a/nanoca_stage_a/cli.py verify-pin --repo-root .
python tools/stage-a/nanoca_stage_a/cli.py probe
```

`verify-pin` is the Stage A verification command: run it in an environment
where the locked patched `nanobot-ai` distribution and the separate
test-only `nanoca-fixture` wheel are installed. The fixture is required to
verify the real `nanobot.channels` entry point; it is not part of the NanoCA
product wheel. The CI gate creates this clean environment automatically.

## Scope exclusions

Not implemented or claimed by Stage A Cleanup: production SBI HTTP/2 traffic,
multipart/N1/N2 parsing, CA SKILL resolution, CA Procedure Runtime, production
CA Tools, Gateway-hosted runtime-services injection, live model traffic,
Owner invocation, tag/release/publication or Stage B. Historical Stage A
verification evidence is retained unchanged; cleanup evidence is generated by
the current branch's cross-platform CI.
