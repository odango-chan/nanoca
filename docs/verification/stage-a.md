# NanoCA Stage A — Verification Record (Windows and Linux)

**Status: executed; both platforms PASS.**
**Verified commit:** `d3caa4dc851a65f87afb72b8cbb24f48b91d0868` (branch `stage-a/out-of-tree-adapter`; clean working tree at run; base `origin/main` = `8c5977adba97f01c64cd9fefb64fb119a265615a`, PR #1 merge).
**Date:** 2026-12-15 (UTC run times in the summaries below).
**Scope:** Stage A only (out-of-tree adapter architecture). Phase B is `NOT_RUN`.

Raw logs and machine-readable summaries for every result below are committed under
[`docs/verification/`](.) and were produced by `scripts/verify.py` (invoked through the
Windows and POSIX wrappers). Every command line, working directory and exit code is
recorded in the header of its log file.

## 1. Result summary

| Check | Windows 11 | Linux (WSL2, Ubuntu 26.04) |
| --- | --- | --- |
| Gate result | **PASS**, exit `0` | **PASS**, exit `0` |
| Gate steps | 19/19 `PASS` | 19/19 `PASS` |
| Verified commit / branch | `d3caa4d` / `stage-a/out-of-tree-adapter` | `d3caa4d` / `stage-a/out-of-tree-adapter` |
| Patched wheel SHA-256 | `746a9c2f077dbac1d65067eeed2e3df411ad977381231bba8c561f035c159960` (2,493,558 bytes) | `b529aedcc8238ecfc9040e84fcc89d7d6da9720178977d9aca8041e4b521b968` (2,493,555 bytes) |
| Patched wheel metadata | `Name=nanobot-ai`, `Version=0.5.0+nanoca.1` | `Name=nanobot-ai`, `Version=0.5.0+nanoca.1` |
| `nanoca verify-pin` | `PASS` (12/12 checks) | `PASS` (12/12 checks) |
| `nanobot plugins list` | exit `0`, lists `nanoca_fixture` + built-ins | exit `0`, lists `nanoca_fixture` + built-ins |
| NanoCA test suite | **47 passed**, 0 failed, 0 skipped (7.75 s) | **47 passed**, 0 failed, 0 skipped (5.24 s) |
| Upstream channel regression | **108 passed**, 0 failed, 0 skipped (11.06 s) | **108 passed**, 0 failed, 0 skipped (6.12 s) |
| Integration-path probe | 11 `PASS` / 2 `FAIL` (known residuals) | 11 `PASS` / 2 `FAIL` (known residuals) |
| Working tree at run | clean (`git status` empty) | clean (`git status` empty) |

Summaries: [`windows/verify-summary.json`](windows/verify-summary.json),
[`linux/verify-summary.json`](linux/verify-summary.json). Runtime: Windows gate
2026-12-15T04:47:29Z–04:50:00Z; Linux gate 2026-12-15T04:47:56Z–04:49:03Z.

## 2. Environments actually used

| Item | Windows | Linux (WSL2) |
| --- | --- | --- |
| OS | Windows 11 (`Windows-11-10.0.26300-SP0`), AMD64 | `Linux-6.18.58.1-microsoft-standard-WSL2-x86_64-with-glibc2.43`, Ubuntu 26.04 |
| Gate driver Python | 3.14.6 (system `python`) | 3.14.4 (system `python3`) |
| Clean venv Python | 3.12.13 (`uv venv --python 3.12 --seed`) | 3.12.13 (`uv venv --python 3.12 --seed`) |
| `uv` | 0.13.10 (`x86_64-pc-windows-msvc`) | 0.13.10 (`x86_64-unknown-linux-gnu`) |
| `git` | 2.55.0.windows.1 | 2.53.0 |
| Installed distributions in the clean venv | `nanobot-ai 0.5.0+nanoca.1`, `nanoca 0.1.0`, `pytest 9.2.0`, `pytest-asyncio 1.5.0` | same |
| `import nanobot` resolves to | `…\validation\windows\venv\Lib\site-packages\nanobot\__init__.py` (outside repo) | `$EVIDENCE_ROOT/venv/lib/python3.12/site-packages/nanobot/__init__.py` (outside repo) |

Sandbox/host adjustments (environment only, not project behaviour):

- The harness denies writes under the real user profile (`~/.nanobot`) and to the default
  `uv` cache lock in this session. `verify.py` redirects `HOME`, `USERPROFILE`, `TMP`,
  `TEMP` (and `TMPDIR` on POSIX) for CLI/test runs, and sets `UV_CACHE_DIR` to the
  evidence directory for build/install commands. No project file depends on this.
- The Linux run cloned the committed branch into `$WORKSPACE` from the
  Windows working repository (so a fresh checkout, not the dirty worktree, was tested)
  and ran the same `scripts/verify.py` through `sh scripts/verify.sh`.

## 3. Commands executed

Windows (from the repository root, clean commit `d3caa4d`):

```powershell
python scripts/verify.py `
  --build-root $BUILD_ROOT `
  --evidence-dir $EVIDENCE_ROOT
# exit 0
```

Linux (in the WSL clone at `$HOME/nanoca-linux`, HEAD `d3caa4d`):

```sh
sh scripts/verify.sh \
  --build-root "$HOME/nanoca-verify/build-linux" \
  --evidence-dir "$HOME/nanoca-verify/linux"
# VERIFY_EXIT=0
```

`verify.py` executes these 19 steps on both platforms (each step has a raw log under
`windows/logs/` and `linux/logs/` with the exact argv, cwd and exit code):

| # | Step | Windows | Linux |
| --- | --- | --- | --- |
| 00 | `scripts/build-upstream-wheel.{ps1,sh}` (fresh pinned checkout → `git apply --check`/`git apply` → local version → `uv build`) | PASS / 0 | PASS / 0 |
| 01 | create clean venv (`uv venv --python 3.12 --seed --clear`) | PASS / 0 | PASS / 0 |
| 02 | install patched wheel | PASS / 0 | PASS / 0 |
| 03 | install dev tools (`pytest`, `pytest-asyncio`) | PASS / 0 | PASS / 0 |
| 04 | install NanoCA editable (`--no-deps`) | PASS / 0 | PASS / 0 |
| 05 | `uv pip check` | PASS / 0 | PASS / 0 |
| 06 | smoke imports (`nanobot`, `nanoca`, `AgentRunner`, `ToolRegistry`, `ChannelManager`, `ChannelRuntimeContext`, `ChannelPlugin.factory`, entry points, discovery) | PASS / 0 | PASS / 0 |
| 07 | `nanobot --version` | PASS / 0 | PASS / 0 |
| 08 | `nanobot --help` | PASS / 0 | PASS / 0 |
| 09 | `nanobot plugins list` (shows `nanoca_fixture` + built-ins) | PASS / 0 | PASS / 0 |
| 10 | `nanoca version` | PASS / 0 | PASS / 0 |
| 11 | `nanoca verify-pin --repo-root <repo> --json …` | PASS / 0 | PASS / 0 |
| 12 | `nanoca probe --json …` | PASS / 0 | PASS / 0 |
| 13 | `python -m pytest tests -q -rs` (NanoCA suite) | PASS / 0 | PASS / 0 |
| 14a | create second clean venv (upstream regression; **no NanoCA installed**) | PASS / 0 | PASS / 0 |
| 14b | install patched wheel into the upstream venv | PASS / 0 | PASS / 0 |
| 14c | install `pytest`, `pytest-asyncio` | PASS / 0 | PASS / 0 |
| 14c2 | install `lark-oapi>=1.5.0,<2.0.0` (only optional SDK exercised by the selected tests; upstream CI installs all channel SDKs) | PASS / 0 | PASS / 0 |
| 14d | upstream regression: `pytest <10 copied test files> -q -rs` | PASS / 0 | PASS / 0 |

Additional manual checks executed during the task (raw evidence in
[`patch-builder/`](patch-builder/) and [`probe/`](probe/)):

- `pytest tests/channels/test_channel_entry_points.py tests/channels/test_channel_factory.py tests/channels/test_channel_plugins.py -q` on the patched upstream checkout → **53 passed** (6 + 10 + 37).
- Full `pytest tests/channels -q` with all channel dependencies installed → **233 passed**, 0 failed, 5 warnings (17.87 s). Without optional SDKs the same tree gave 154 passed / 2 failed / 4 skipped (missing `nh3`, `python-telegram-bot`), confirming those failures were environmental.
- `ruff check` on changed upstream files → all checks passed.
- Negative guard tests (temporary locks): `local_version == public 0.5.0` refused; patch SHA-256 mismatch refused; `PENDING` patch SHA refused (exit 1 each) — see `patch-builder/logs/guard-*.err`.
- Clean-venv generic smoke with an unrelated demo entry-point package (no NanoCA): `nanobot --version` → `nanobot v0.5.0+nanoca.1`; `discover_plugins()` includes `demoext`; `ChannelManager(..., runtime_services=…)` constructs it through `ChannelPlugin.factory` with the injected service; `nanobot plugins list` shows it — `patch-builder/logs/smoke-*.log`.

## 4. Build provenance and artifact hashes

| Item | Value |
| --- | --- |
| Upstream repository / tag / commit | `https://github.com/HKUDS/nanobot` / `v0.5.0` / `55265dcede0f97d79f2c68ad61aaa6164d4fe9b3` (tag verified to resolve to this commit) |
| Distribution / public version / local version | `nanobot-ai` / `0.5.0` / `0.5.0+nanoca.1` |
| Patches applied (order, SHA-256) | `0001` `91f2ad33038bbdbb849d094ba5c6bc751ba100169030651a2ec5d0dde75644e3`; `0002` `e795dcbd1cf07e3c3b74cdc51df895d5d899a47845bace14fa674ee0cf8c4378`; `0003` `073d30a065d4cc3b969082172a68956645806e984f07a3f84a6ace76beb8ed96` |
| Per-patch `git apply --check` / `git apply` exits | `0/0`, `0/0`, `0/0` on both platforms; every hash equals the lock value and `series` order |
| Windows build manifest | [`windows/build-manifest.json`](windows/build-manifest.json) (`built_at` 2026-12-15T04:47:30Z) |
| Linux build manifest | [`linux/build-manifest.json`](linux/build-manifest.json) (`built_at` 2026-12-15T04:47:56Z) |
| Windows wheel | `nanobot_ai-0.5.0+nanoca.1-py3-none-any.whl`, SHA-256 `746a9c2f077dbac1d65067eeed2e3df411ad977381231bba8c561f035c159960` |
| Linux wheel (gate) | `nanobot_ai-0.5.0+nanoca.1-py3-none-any.whl`, SHA-256 `b529aedcc8238ecfc9040e84fcc89d7d6da9720178977d9aca8041e4b521b968` |
| Wheel content checks (both) | contains `nanobot/channels/{registry,context,plugin,manager,__init__}.py`, `licenses/LICENSE`, `licenses/THIRD_PARTY_NOTICES.md`; filename matches lock; metadata `Name=nanobot-ai`, `Version=0.5.0+nanoca.1` |
| Build source handling | fresh checkout of the pinned commit created under the external build root; patches applied there; `pyproject.toml` version rewritten to the lock's local version in that temporary checkout only; `NANOBOT_SKIP_WEBUI_BUILD=1`; repository never contains upstream source |

Build determinism observation (honest record): the Windows wheel SHA-256 was reproduced
byte-identically by two independent builds (patch-builder's final build and the Lead
verification gate build), and that same artifact was used for the clean-venv smoke:
`746a9c2f…`. Linux wheel hashes differed between runs (`37f68c86…` for patch-builder's
`build-sh`, `b529aedc…` for the Lead gate build).
The wheel is pure-Python (`py3-none-any`); each build verified `METADATA`
`Version=0.5.0+nanoca.1` and the same patched modules and patch hashes. The recorded
SHA-256 is the artifact actually exercised by that verification run; source provenance is
fixed by the pinned commit plus the three patch SHA-256 values. Wheels are not committed
to the repository.

## 5. Test results

### 5.1 NanoCA test suite (47 tests)

`python -m pytest tests -q -rs -p no:cacheprovider` → **47 passed, 0 skipped** on both
platforms (Windows 7.75 s; Linux 5.24 s). Breakdown by file (`--collect-only`):

| File | Tests | Covers |
| --- | --- | --- |
| `tests/test_channel_fixture_discovery.py` | 5 | entry-point + built-in discovery, `enabled_names` filter, descriptor targets, dependency-free plugin module |
| `tests/test_channel_fixture_runtime.py` | 6 | factory/context load via `ChannelManager`, start/stop lifecycle, status, async CM, outbound dispatch, explicit `config_path` isolation |
| `tests/test_executor_injection.py` | 9 | `runtime_services={"executor": …}` injection/transform on bus, passthrough default, validation, isolation |
| `tests/test_builtin_channel_regression.py` | 8 | built-in descriptors + runtime loading, no vendored upstream, retained license/notices, pinned installed version, patched API surface, shim purity |
| `tests/test_integration_path.py` | 14 | probe structure/verdicts/cleanup, installed `nanoca_fixture` discovery, synthetic baseline/patched verdict derivation, shim POC, public-surface guard |
| `tests/test_upstream_lock.py` | 5 | exact pin, series + SHA-256, retained license/provenance, no vendored upstream + exact dependency, installed distribution check |

No `SKIPPED` items in the NanoCA suite.

### 5.2 Upstream channel regression (108 tests)

Run from a copy of the patched upstream `tests/` against the **installed patched wheel**
in a venv that does **not** have NanoCA installed (so built-in discovery is not affected by
the external `nanoca_fixture` entry point), with `HOME`/`TMP` redirected:

- Selectors: `test_channel_plugins.py`, `test_base_channel.py`, `test_channel_contracts.py`, `test_channel_manager_{compaction_notices,concurrency,delta_coalescing,hot_reload,reasoning}.py`, plus the new `test_channel_entry_points.py` and `test_channel_factory.py` (10 files).
- Result: **108 passed, 0 failed, 0 skipped** on Windows (11.06 s) and Linux (6.12 s).
- Logs: `windows/logs/14d-upstream-regression.log`, `linux/logs/14d-upstream-regression.log`.

Supplementary evidence from patch-builder (fresh patched source, all channel SDKs via
`scripts/install_channel_dependencies --all-channels`, `HOME` redirected):
`tests/channels` full directory → **233 passed**, 0 failed, 5 warnings;
targeted 3 files → 53 passed; `ruff check` clean. Logs under [`patch-builder/logs/`](patch-builder/logs/).

## 6. Integration-path probe (baseline vs post-patch)

Full analysis and check definitions: [`docs/integration-path-analysis.md`](../integration-path-analysis.md).
Probe evidence committed under [`probe/baseline/`](probe/baseline/) and
[`probe/postpatch/`](probe/postpatch/); the final gate probes are
[`windows/probe-final.json`](windows/probe-final.json) and
[`linux/probe-final.json`](linux/probe-final.json).

| Verdict | Baseline (public `0.5.0`) | Post-patch (`0.5.0+nanoca.1`, prebuild) | Gate final (Windows) | Gate final (Linux) |
| --- | --- | --- | --- | --- |
| `PUBLIC_EXTENSION` | `true` | `true` | `true` | `true` |
| `EXTERNAL_CHANNEL_DISCOVERY` | `false` | `true` | `true` | `true` |
| `DI_CONTRACT` | `false` | `true` | `true` | `true` |
| `RUNTIME_LOADING` | `false` | `true` | `true` | `true` |
| `SHIM_PARTIAL_CAPABILITY` | `true` | `true` | `true` | `true` |
| `SHIM_SUFFICIENT` | `false` | `false` | `false` | `false` |
| `PATCH_PRESENT` | `false` | `true` | `true` | `true` |
| `PATCH_REQUIRED` | `true` | `false` | `false` | `false` |
| `ZERO_PATCH_POSSIBLE` | `false` | `false` | `false` | `false` |
| Check statuses | 6 PASS / 7 FAIL | 11 PASS / 2 FAIL | 11 PASS / 2 FAIL | 11 PASS / 2 FAIL |

The two residual `FAIL` checks in the post-patch runs are intentional and documented:
`gateway_injection_hook` (the upstream gateway still constructs `ChannelManager` without a
host hook/`runtime_services`) and `shim_discoverable_by_upstream` (the shim POC is not an
entry point; the production fixture is). They do not block external-channel loading via
the `nanobot.channels` entry point. `PUBLIC_EXTENSION` is a surface-import check, and
`ZERO_PATCH_POSSIBLE=false` reflects that the installed distribution is a local build
(`+nanoca.1`), not an unmodified upstream release — see the analysis document for
definitions and the exact zero-patch acceptance criteria.

## 7. License, provenance and cross-platform findings

- `LICENSE`, `THIRD_PARTY_NOTICES.md` and the archived upstream README
  (`docs/upstream/nanobot-v0.5.0-README.md`) are retained; the lock records their canonical
  LF SHA-256 values and `verify-pin` compares them (`license.retained` PASS on both OSes):
  - `LICENSE`: `f69260cd9a0a4e074c3d5e7140989303042fa3626a7564d9bb6893043e0d4fce`
  - `THIRD_PARTY_NOTICES.md`: `cb25bb18de671cc1f00dc5bb8810877584025545e94d586afd05af79ba3d05ac`
  - `docs/upstream/nanobot-v0.5.0-README.md`: `16260c7e452d47011868833083a4702daff7c5b5fe525b001995a4db5ee73253`
  These are the LF bytes of the upstream Git blobs (unmodified upstream content). The
  archived README is provenance documentation, not a source copy.
- **Cross-platform finding (fixed):** Git for Windows had `core.autocrlf=true`, so the
  initial commit's Windows checkout of `LICENSE`, `THIRD_PARTY_NOTICES.md` and the archived
  README was CRLF; the first Linux gate run failed `license.retained` and
  `provenance.upstream_readme` because the lock recorded those CRLF hashes. Commit
  `d3caa4dc851a65f87afb72b8cbb24f48b91d0868` pins `LICENSE`,
  `THIRD_PARTY_NOTICES.md`, `*.md`, `*.lock`, `*.sh`, `patches/nanobot/series` to LF in
  `.gitattributes` (`*.patch` is `-text`, preserving exact bytes for SHA-256 and
  `git apply`), records the canonical LF hashes, and refreshes the working tree. Both
  gates above were re-run from that commit and pass; fresh Windows clones now check out LF
  for these files.
- `nanoca verify-pin` also verifies that `nanobot` is imported from the installed
  distribution (not a repository copy), that the installed `nanobot-ai` version equals
  `0.5.0+nanoca.1`, that no vendored upstream tree or `.gitmodules` exists, and that the
  `nanoca_fixture` entry point is registered.
- The patched `nanobot-ai` wheel ships `licenses/LICENSE` and
  `licenses/THIRD_PARTY_NOTICES.md`; the NanoCA wheel ships the same two files.

## 8. NOT_RUN items (explicit)

| Item | Status | Why |
| --- | --- | --- |
| Full `nanobot gateway` process start with the external channel | `NOT_RUN` | No provider/model credentials are used in Stage A; the probe's `gateway_external_channel_path` check is explicitly a derived composition check (`full_gateway_process_started=false`), not a gateway execution. Channel loading through `ChannelManager` (the gateway's own construction path) IS executed. |
| `nanobot channels status`, `channels login`, onboarding, WebUI feature discovery | `NOT_RUN` | Not required for the Stage A fixture; `nanobot plugins list` was executed and shows `nanoca_fixture`. These consumers use the same registry. |
| Live model/provider run or real SBI traffic | `NOT_RUN` | Out of Stage A scope; no SBI business is implemented. |
| Stage B (SBI HTTP/2, multipart/N1/N2, CA SKILL resolver, `ca-runtime-next`, Owner call, source trimming) | `NOT_RUN` | Explicitly out of scope for this PR. |
| Future upstream zero-patch proof against a public release | `NOT_RUN` | No upstream release with equivalent extension points exists at this pin; verdict logic is unit-tested synthetically. |
| Merge, Ready state, tag, release, visibility change | `NOT_RUN` (not performed) | Prohibited; PR remains Draft/Open. |
| GitHub Actions execution | `NOT_RUN` | No CI workflow was added or executed; verification was run locally on both platforms as recorded above. |

## 9. Evidence index

| Path | Contents |
| --- | --- |
| [`windows/verify-summary.json`](windows/verify-summary.json) | machine summary for the Windows gate: steps/exit codes, environment, git head/status, wheel hash/content checks, smoke facts, test counts, patch statuses |
| [`windows/logs/`](windows/logs/) | raw logs for all 19 Windows gate steps |
| [`windows/build-manifest.json`](windows/build-manifest.json), [`windows/build-logs/`](windows/build-logs/) | pin/checkout/patch/wheel manifest and raw fetch/apply/build logs |
| [`windows/verify-pin.json`](windows/verify-pin.json), [`windows/probe-final.json`](windows/probe-final.json) | pin verification report and probe JSON from the gate venv |
| [`linux/…`](linux/) | same set for Linux (WSL2 clone at `d3caa4d`): summary, 19 step logs, build manifest/logs, verify-pin, probe |
| [`probe/baseline/`](probe/baseline/), [`probe/postpatch/`](probe/postpatch/) | probe-only evidence: JSON reports (13 checks + verdicts), raw stdout/stderr, environment, commands, summaries, `installed-facts.txt`, `nanobot plugins list` output, integration-path pytest log |
| [`patch-builder/`](patch-builder/) | supplementary upstream evidence: final build manifest (Windows/Linux), full `tests/channels` 233-passed log, targeted 53-passed logs, clean-venv smoke log, negative guard outputs |

## 10. Reproduce

```powershell
# Windows (from a clean checkout of the branch)
python scripts/verify.py `
  --build-root "$env:TEMP\nanoca-verify-build" `
  --evidence-dir "$env:TEMP\nanoca-verify-evidence"
```

```sh
# Linux / WSL (from a clean checkout of the branch)
sh scripts/verify.sh \
  --build-root "${TMPDIR:-/tmp}/nanoca-verify-build" \
  --evidence-dir "${TMPDIR:-/tmp}/nanoca-verify-evidence"
```

Both commands rebuild the patched wheel from the pinned commit and the committed patch
series, create clean environments, install the exact `nanobot-ai==0.5.0+nanoca.1` wheel,
run the NanoCA suite and the upstream channel regression, and write the same summary/log
structure as this directory. The gate fails closed on a patch-hash/lock mismatch, a wheel
version mismatch, a missing external entry point, a missing factory/runtime-services
contract, or a falling-back-to-public distribution.
