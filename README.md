# NanoCA

NanoCA is the **Connection Agent** distribution built **out-of-tree** on top of
[Nanobot](https://github.com/HKUDS/nanobot). NanoCA does not vendor, copy or fork
Nanobot source: it pins an exact `nanobot-ai` distribution, owns only
Connection-Agent-specific adapter code, and carries a minimal, generic upstream
patch set only where the pinned Nanobot public extension surface is insufficient.

- **Stage A (this branch): out-of-tree Adapter architecture correction.**
  Source-level Nanobot import has been removed from the working tree; the
  upstream pin, minimal generic patch set, adapter/local-shim code, external
  channel fixture and verification tooling are in place. It is delivered as a
  **Draft PR** for independent Owner acceptance.
- **No Connection Agent business functionality exists yet.** There is no Python
  SBI HTTP/2 Channel, no multipart/N1/N2 business parsing, no CA SKILL resolver,
  no `ca-runtime-next` integration, no Owner call and no source trimming in this
  change. **Phase B remains NOT_RUN.**
- The historical `ca-nanobot` out-of-tree Adapter route and its ADR-0001 are
  neither deprecated nor replaced by this change.

## Architecture

```text
HKUDS/nanobot v0.5.0 (pinned commit; NOT vendored in this repository)
        │  public extension surface + minimal generic patch set
        ▼
nanobot-ai==0.5.0+nanoca.1 (built from pinned SHA + patches/nanobot/*)
        │  entry point group `nanobot.channels` + ChannelPlugin.factory
        ▼
nanoca (this repository)
  nanoca/channels/    external channel fixture (Stage A only; no SBI business)
  nanoca/adapters/    local shim, executor contract, integration-path probe
  nanoca/bootstrap/   upstream lock, pin verification, repository checks
  nanoca/runtime/     thin lifecycle wrapper around upstream ChannelManager
  patches/nanobot/    minimal generic upstream patch set (+ series, SHA-256 in lock)
  upstream/           upstream/nanobot.lock (single pin authority)
  scripts/            fetch upstream, build patched wheel, verify gate
  tests/              fixture, DI, lifecycle, discovery and pin tests
```

### Integration policy

NanoCA follows `ca-nanobot` ADR-0001:

```text
public extension  ->  local shim  ->  minimal patch
```

Zero-patch is preferred. The path chosen here was decided by evidence, not
assumption:

- **Public extension was insufficient** at Nanobot v0.5.0 for out-of-tree
  channels: `nanobot.channels.registry` scans only in-tree
  `nanobot/channels/<name>/manifest.py` packages (unlike tools, which already
  use `entry_points(group="nanobot.tools")`), and `ChannelManager` /
  `nanobot gateway` have no channel-registration, channel-factory or runtime
  dependency-injection hook.
- **A local shim alone was insufficient** for runtime integration: it can build
  a `BaseChannel` subclass and inject an executor by constructor, and can drive
  `ChannelManager` lifecycle when it owns the bootstrap, but it cannot make the
  Nanobot runtime/CLI discover and load the external channel without
  monkeypatching, faking the `nanobot.*` package path, or duplicating gateway
  internals.
- **A minimal generic upstream patch is therefore applied** (three patches):
  external channel entry-point discovery (`nanobot.channels`); a generic channel
  factory / `ChannelRuntimeContext` / `runtime_services` contract so an external
  factory can receive host-injected dependencies; and a generic documentation
  section for out-of-tree channel packages. The patch contains no SBI or
  Connection Agent semantics.
- **Zero-patch is not claimed** at this pin. See
  [docs/integration-path-analysis.md](docs/integration-path-analysis.md) for the
  baseline and post-patch probe evidence and
  [docs/upgrade-upstream.md](docs/upgrade-upstream.md) for the steps that would
  retire the patches once upstream provides equivalent public extension points.

The local shim (`nanoca/adapters/`) uses only Nanobot's public/declared API; it
does not monkeypatch, does not fake Python package paths and does not copy
upstream modules.

## Pinned upstream baseline

| Field | Value |
| --- | --- |
| Upstream repository | <https://github.com/HKUDS/nanobot> |
| Release tag | `v0.5.0` |
| Commit | `55265dcede0f97d79f2c68ad61aaa6164d4fe9b3` |
| Python distribution | `nanobot-ai` (public `0.5.0`) |
| Patched local version | `0.5.0+nanoca.1` |
| Integration mode | `minimal-patch` (generic extension points only) |
| Patch set | `patches/nanobot/series` (order + SHA-256 in lock) |
| Lock record | [`upstream/nanobot.lock`](upstream/nanobot.lock) |
| Archived upstream README | [`docs/upstream/nanobot-v0.5.0-README.md`](docs/upstream/nanobot-v0.5.0-README.md) |

NanoCA pins the distribution exactly:
`nanobot-ai==0.5.0+nanoca.1`. It never falls back to the public `0.5.0` release,
because the public release does not contain the generic extension points the
external channel contract relies on.

## License and third-party notices

- [`LICENSE`](LICENSE) (MIT) and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)
  are retained **byte-identical** to upstream `v0.5.0`; their SHA-256 values are
  recorded in `upstream/nanobot.lock` and verified by `nanoca verify-pin`.
- The archived upstream README is retained only for provenance; it is not a
  source copy.

## Install and verify

Requirements: a Python >= 3.11 driver, [`uv`](https://docs.astral.sh/uv/) and `git`. The
build and verification toolchain is locked in [`upstream/nanobot.lock`](upstream/nanobot.lock)
`[toolchain]` (Python 3.12.13, uv 0.13.10, Hatchling 1.33.0 and the full build/verification
environment); the scripts create their own locked toolchain/venvs outside the repository and
fail closed on any version mismatch.

```powershell
# 1. fetch the pinned upstream source OUTSIDE this repository and verify its SHA
powershell -ExecutionPolicy Bypass -File scripts/fetch-upstream.ps1

# 2. apply patches/nanobot/series in order, build nanobot-ai 0.5.0+nanoca.1
powershell -ExecutionPolicy Bypass -File scripts/build-upstream-wheel.ps1

# 3. create a clean environment, install the patched wheel + NanoCA, run the gate
powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
```

POSIX counterparts:

```sh
sh scripts/fetch-upstream.sh
sh scripts/build-upstream-wheel.sh
sh scripts/verify.sh
```

Individual entry points:

```text
nanoca version
nanoca verify-pin --repo-root . --json <path>
nanoca probe --json <path>
python -m pytest tests -q
python -m nanoca.adapters.probe --json <path>
nanobot plugins list        # built-in channels + nanoca_fixture
```

The build tooling always materializes upstream source in a temporary directory
outside the repository, checks `git apply --check` per patch before applying,
verifies the exact locked toolchain (uv, Python, Hatchling and the build-requirement
set) in a dedicated build venv, uses a unique local version, and records
patch/wheel SHA-256 values, locked/actual toolchain versions and raw logs. It never
writes to `site-packages` at runtime and never commits upstream source into this
repository. Build and evidence roots default outside the repository (or via
`NANOCA_BUILD_ROOT` / `NANOCA_EVIDENCE_DIR`).

## Verification evidence

Both platforms were verified locally from commit `3e933a089` with a clean working tree,
using the committed lock, patches and scripts; the same gate runs in GitHub Actions for pull
requests.

- **Local Windows 11 and Linux (WSL2 Ubuntu 26.04):** `scripts/verify.*` exit `0`, 22/22 steps
  `PASS`; patched wheel built from the pinned commit + patches with every
  `git apply --check`/`git apply` exit `0` and SHA-256 matching the lock; `nanoca verify-pin`
  PASS (13/13); `nanobot plugins list` shows `nanoca_fixture` alongside built-ins;
  public-path scan 134 tracked files / 0 findings.
- **GitHub Actions ([run 49487288200](https://github.com/odango-chan/nanoca/actions/runs/49487288200)):**
  Ubuntu **PASS** and Windows **PASS**, **0 failed jobs**; same 22 steps, tests, verify-pin
  and wheel hashes as local. CI logs/artifacts are committed under
  [docs/verification/ci/](docs/verification/ci/).
- **Toolchain lock:** Python 3.12.13, uv 0.13.10, Hatchling 1.33.0, filelock 4.6.0,
  loguru 0.8.0 and the full pinned build environment; manifests record locked=actual values
  on both platforms and the build fails closed on mismatch.
- **Tests:** NanoCA suite **51 passed, 0 skipped** and upstream channel regression
  **108 passed, 0 skipped** on each local/CI platform. Historical patch-builder evidence: full
  upstream `tests/channels` 233 passed with all channel SDKs installed.
- **Artifacts:** Windows wheel SHA-256 `746a9c2f077dbac1d65067eeed2e3df411ad977381231bba8c561f035c159960`;
  Linux wheel SHA-256 `b529aedcc8238ecfc9040e84fcc89d7d6da9720178977d9aca8041e4b521b968`.
  Wheels are not committed; their full provenance is in the build manifests. The exact
  toolchain lock reproduced both previously recorded hashes on their platforms.
- **Integration path:** baseline probe 6 `PASS` / 7 `FAIL` → post-patch 11 `PASS` /
  2 `FAIL` (two known residuals: upstream gateway injection hook and shim discoverability);
  see [docs/integration-path-analysis.md](docs/integration-path-analysis.md).
- **P1 remediation:** public-path cleanup (history rewritten on the feature branch only;
  before 75 files / 515 pattern hits → after 0), minimal CI and the exact toolchain lock are
  recorded in [docs/verification/p1-remediation.md](docs/verification/p1-remediation.md).

Full commands, environments, exit codes, test counts, SKIPPED/`NOT_RUN` items, raw logs and
build manifests: [docs/verification/stage-a.md](docs/verification/stage-a.md) and
[docs/verification/](docs/verification/). Delivery report with the required answers:
[docs/DELIVERY_REPORT.md](docs/DELIVERY_REPORT.md). Nothing that was not executed is
claimed as passed.

## Upgrading Nanobot

See [docs/upgrade-upstream.md](docs/upgrade-upstream.md). In short: pick an
exact tag/SHA, update `upstream/nanobot.lock` (including `[toolchain]` if the
toolchain changes), fetch to a temp directory outside the repository,
re-apply/regenerate the minimal patch series, build the patched wheel with a
new unique local version using the locked toolchain, update NanoCA's exact
dependency, run the cross-platform gate (also run by CI on PRs), and update the
verification record. Never follow floating `main`.

## Scope boundaries for Stage A

Not implemented and not claimed: real SBI HTTP/2 business, multipart / N1 / N2
parsing, CA SKILL resolver, `ca-runtime-next` integration, Owner invocation,
source trimming, publication, tags or releases. This PR is Draft/Open and is not
merged, marked Ready, tagged or published by its author.
