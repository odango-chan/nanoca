# NanoCA Stage A — Verification Record (Windows and Linux)

**Status: executed; both local platforms PASS; GitHub Actions Ubuntu + Windows PASS (0 failed jobs).**
**Verified commit:** `3e933a089395c777c88b230210a1a2d657ad211f` (branch `stage-a/out-of-tree-adapter`; clean working tree at run; base `origin/main` = `8c5977adba97f01c64cd9fefb64fb119a265615a`, PR #1 merge).
**Date:** 2026-12-15 (UTC run times in the summaries below).
**Scope:** Stage A only (out-of-tree adapter architecture). Phase B is `NOT_RUN`.
**P1 remediation:** public-path cleanup (P1-01), minimal CI (P1-02) and the exact toolchain lock (P1-03) are recorded in [`p1-remediation.md`](p1-remediation.md); the machine-readable path audit is [`p1-public-path-audit.json`](p1-public-path-audit.json).

Raw logs and machine-readable summaries for every result below are committed under
[`docs/verification/`](.) and were produced by `scripts/verify.py` (invoked through the
Windows and POSIX wrappers). Every command line, working directory and exit code is
recorded in the header of its log file. Local absolute roots in evidence are replaced with
stable placeholders (`$WORKSPACE`, `$BUILD_ROOT`, `$EVIDENCE_ROOT`, `$HOME`, `$TEMP`).

## 1. Result summary

| Check | Windows 11 (local) | Linux (WSL2, local) | CI Ubuntu | CI Windows |
| --- | --- | --- | --- | --- |
| Gate result | **PASS**, exit `0` | **PASS**, exit `0` | **PASS** | **PASS** |
| Gate steps | 22/22 `PASS` | 22/22 `PASS` | 22/22 `PASS` | 22/22 `PASS` |
| Verified commit / branch | `3e933a0` / `stage-a/out-of-tree-adapter` | `3e933a0` (clean clone) | `3e933a0` (PR head) | `3e933a0` (PR head) |
| Patched wheel SHA-256 | `746a9c2f077dbac1d65067eeed2e3df411ad977381231bba8c561f035c159960` (2,493,558 bytes) | `b529aedcc8238ecfc9040e84fcc89d7d6da9720178977d9aca8041e4b521b968` (2,493,555 bytes) | `b529aedc…` | `746a9c2f…` |
| Patched wheel metadata | `Name=nanobot-ai`, `Version=0.5.0+nanoca.1` | same | same | same |
| `nanoca verify-pin` | `PASS` (13/13 checks) | `PASS` (13/13) | `PASS` (13/13) | `PASS` (13/13) |
| `nanobot plugins list` | exit `0`, lists `nanoca_fixture` + built-ins | same | same | same |
| NanoCA test suite | **51 passed**, 0 failed, 0 skipped (14.90 s) | **51 passed**, 0 skipped (16.45 s) | **51 passed**, 0 skipped (3.31 s) | **51 passed**, 0 skipped (4.89 s) |
| Upstream channel regression | **108 passed**, 0 skipped (14.35 s) | **108 passed**, 0 skipped (10.08 s) | **108 passed**, 0 skipped (5.27 s) | **108 passed**, 0 skipped (7.86 s) |
| Integration-path probe | 11 `PASS` / 2 `FAIL` (known residuals) | 11 `PASS` / 2 `FAIL` | 11 `PASS` / 2 `FAIL` | 11 `PASS` / 2 `FAIL` |
| Public-path scan | 134 files, 0 findings | 134 files, 0 findings | 134 files, 0 findings | 134 files, 0 findings |
| Working tree at run | clean (`git status` empty) | clean | clean | clean |

Summaries: [`windows/verify-summary.json`](windows/verify-summary.json),
[`linux/verify-summary.json`](linux/verify-summary.json),
[`ci/ubuntu/verify-summary.json`](ci/ubuntu/verify-summary.json),
[`ci/windows/verify-summary.json`](ci/windows/verify-summary.json).

Runtime (UTC): local Windows gate 2026-12-15T07:23:23Z–07:27:46Z; local Linux gate
2026-12-15T07:24:12Z–07:26:11Z; CI Ubuntu summary 07:21:52Z–07:22:15Z; CI Windows summary
07:22:07Z–07:22:58Z.

**GitHub Actions (P1-02):** run
[49487288200](https://github.com/odango-chan/nanoca/actions/runs/49487288200) on
`3e933a089` — [Verify Ubuntu](https://github.com/odango-chan/nanoca/actions/runs/49487288200/job/152345022110)
**PASS** (31 s) and [Verify Windows](https://github.com/odango-chan/nanoca/actions/runs/49487288200/job/152345021516)
**PASS** (1 m 19 s); **Failed Jobs: 0**. CI evidence is committed under [`ci/`](ci/)
(see [`ci/README.md`](ci/README.md)). The final docs/evidence commit re-runs the same
workflow; its run is shown in the PR checks for the final head.

## 2. Environments actually used

| Item | Windows 11 (local) | Linux (WSL2, local) | CI Ubuntu | CI Windows |
| --- | --- | --- | --- | --- |
| OS / platform | `Windows-11-10.0.26300-SP0`, AMD64 | `Linux-6.18.58.1-microsoft-standard-WSL2-x86_64-with-glibc2.43` (Ubuntu 26.04) | `Linux-7.0.0-1020-azure-x86_64-with-glibc2.43` (ubuntu-latest) | `Windows-2025Server-10.0.26100-SP0`, AMD64 |
| Gate driver Python | 3.14.6 (system `python`) | 3.14.4 (system `python3`) | 3.12.16 (setup-python 3.12) | 3.12.10 (setup-python 3.12) |
| Locked build/venv Python | 3.12.13 | 3.12.13 | 3.12.13 | 3.12.13 |
| `uv` | 0.13.10 (`x86_64-pc-windows-msvc`) | 0.13.10 (`x86_64-unknown-linux-gnu`) | 0.13.10 (`x86_64-unknown-linux-gnu`) | 0.13.10 (`x86_64-pc-windows-msvc`) |
| `git` | 2.55.0.windows.1 | 2.53.0 | 2.56.1 | 2.56.1.windows.2 |
| Installed distributions in the clean venv | `nanobot-ai 0.5.0+nanoca.1`, `nanoca 0.1.0`, `pytest 9.2.0`, `pytest-asyncio 1.5.0` | same | same | same |
| `import nanobot` resolves to | `$EVIDENCE_ROOT\venv\Lib\site-packages\nanobot\__init__.py` (outside repo) | `$EVIDENCE_ROOT/venv/lib/python3.12/site-packages/nanobot/__init__.py` (outside repo) | outside checkout | outside checkout |

The driver Python only needs to be >= 3.11; the gate creates the clean/upstream venvs and
the wheel build with the **locked** Python 3.12.13 from the lock and fails closed if the
actual version differs. CI installs a 3.12 driver because GitHub's toolcache does not offer
exact 3.12.13 for Windows 2025; uv resolves/downloads the exact 3.12.13 for the locked
build/venv steps.

### 2.1 Locked toolchain (P1-03)

All versions below are exact pins in [`upstream/nanobot.lock`](../../upstream/nanobot.lock)
`[toolchain]` (no ranges). Both local gates and both CI jobs recorded `locked == actual` for
Python, uv and every build requirement in the build manifests.

| Scope | Pin |
| --- | --- |
| Python (build + clean venvs + upstream-regression venv) | `3.12.13` |
| uv | `0.13.10` |
| Build environment (`[toolchain.build]`) | `hatchling 1.33.0`, `filelock 4.6.0`, `loguru 0.8.0`, `packaging 26.4`, `pathspec 1.1.1`, `pluggy 1.7.0`, `tomlkit 0.15.3`, `trove-classifiers 2026.9.21.13` |
| Windows-only build env (`[toolchain.build.windows]`) | `colorama 0.4.6`, `win32-setctime 1.2.1` |
| Verification tools | `pytest 9.2.0`, `pytest-asyncio 1.5.0`, `lark-oapi 1.9.0` |

Prior manifests recorded Python `"3.12"` (request) and `uv 0.13.10`, but not Hatchling; local
caches showed Hatchling 1.33.0 on Windows and 1.32.4 on the WSL environment. The unified lock
pins Hatchling 1.33.0, replaces the unpinned upstream build requirements with a pinned
toolchain venv built with `--no-build-isolation`, and was re-verified on both platforms.
`filelock` is 4.6.0 (not 4.6.1) because 4.6.1 was absent from the WSL environment's
configured package mirror; 4.6.0 is on both indices. Full rationale and negative checks:
[`p1-remediation.md`](p1-remediation.md), [`p1-negative-toolchain.log`](p1-negative-toolchain.log).

Sandbox/host adjustments (environment only, not project behaviour):

- `verify.py` redirects `HOME`, `USERPROFILE`, `TMP`, `TEMP` (and `TMPDIR` on POSIX) for
  CLI/test runs, and sets `UV_CACHE_DIR` to the evidence directory for build/install
  commands. Build scripts default `UV_CACHE_DIR` to the build root if unset. No project file
  depends on this.
- Evidence and build roots are kept **outside** the repository (`NANOCA_EVIDENCE_DIR` /
  `NANOCA_BUILD_ROOT`, defaulting under the system temp directory). This matters for
  `verify-pin`: it requires the installed `nanobot` import to be outside the repository.
- The local Linux run cloned the committed branch into a fresh checkout and ran the same
  `scripts/verify.py` through `sh scripts/verify.sh`; it was not the dirty worktree.

## 3. Commands executed

Windows (from a clean checkout of `3e933a0`; evidence/build roots outside the repo):

```powershell
$env:NANOCA_BUILD_ROOT = "$BUILD_ROOT"
$env:NANOCA_EVIDENCE_DIR = "$EVIDENCE_ROOT"
python scripts/verify.py
# exit 0
```

Linux (fresh clone, HEAD `3e933a0`):

```sh
NANOCA_BUILD_ROOT="$BUILD_ROOT" NANOCA_EVIDENCE_DIR="$EVIDENCE_ROOT" sh scripts/verify.sh
# exit 0 (VERIFY_EXIT=0)
```

CI runs the same wrappers with `NANOCA_EVIDENCE_DIR` / `NANOCA_BUILD_ROOT` under
`runner.temp` (see [`.github/workflows/stage-a-verify.yml`](../../.github/workflows/stage-a-verify.yml)).

`verify.py` executes these **22** steps on both platforms (each step has a raw log under
`<platform>/logs/` with the exact argv, cwd and exit code; identical steps run in CI):

| # | Step | Windows | Linux |
| --- | --- | --- | --- |
| — | `public-path-scan` (tracked files, generic local-path patterns) | PASS / 0 | PASS / 0 |
| 00 | `scripts/build-upstream-wheel.{ps1,sh}` (toolchain preflight → fresh pinned checkout → patch SHA-256 + `git apply --check`/`git apply` → local version → `uv build --no-build-isolation`) | PASS / 0 | PASS / 0 |
| 01 | create clean venv (`uv venv --python 3.12.13 --seed --clear`) | PASS / 0 | PASS / 0 |
| 02 | install patched wheel | PASS / 0 | PASS / 0 |
| 03 | install exact dev tools (`pytest==9.2.0`, `pytest-asyncio==1.5.0`) | PASS / 0 | PASS / 0 |
| 04 | install NanoCA editable (`--no-deps`) | PASS / 0 | PASS / 0 |
| 05 | `uv pip check` | PASS / 0 | PASS / 0 |
| 05b | verify installed toolchain (Python + distribution versions vs lock) | PASS / 0 | PASS / 0 |
| 06 | smoke imports (`nanobot`, `nanoca`, `AgentRunner`, `ToolRegistry`, `ChannelManager`, `ChannelRuntimeContext`, `ChannelPlugin.factory`, entry points, discovery) | PASS / 0 | PASS / 0 |
| 07 | `nanobot --version` | PASS / 0 | PASS / 0 |
| 08 | `nanobot --help` | PASS / 0 | PASS / 0 |
| 09 | `nanobot plugins list` (shows `nanoca_fixture` + built-ins) | PASS / 0 | PASS / 0 |
| 10 | `nanoca version` | PASS / 0 | PASS / 0 |
| 11 | `nanoca verify-pin --repo-root <repo> --json …` | PASS / 0 | PASS / 0 |
| 12 | `nanoca probe --json …` | PASS / 0 | PASS / 0 |
| 13 | `python -m pytest tests -q -rs` (NanoCA suite) | PASS / 0 | PASS / 0 |
| 14a | create second clean venv (upstream regression; **no NanoCA installed**) with locked Python | PASS / 0 | PASS / 0 |
| 14b | install patched wheel into the upstream venv | PASS / 0 | PASS / 0 |
| 14c | install exact `pytest==9.2.0`, `pytest-asyncio==1.5.0` | PASS / 0 | PASS / 0 |
| 14c2 | install exact `lark-oapi==1.9.0` (only optional SDK exercised by the selected tests; upstream CI installs all channel SDKs) | PASS / 0 | PASS / 0 |
| 14c3 | verify upstream-regression toolchain (Python, nanobot-ai, lark-oapi vs lock) | PASS / 0 | PASS / 0 |
| 14d | upstream regression: `pytest <10 copied test files> -q -rs` | PASS / 0 | PASS / 0 |

Additional manual checks executed during the task (raw evidence in
[`patch-builder/`](patch-builder/) and [`probe/`](probe/); these are implementation-time
supplementary evidence retained for provenance, not re-run by the P1 gate):

- `pytest tests/channels/test_channel_entry_points.py tests/channels/test_channel_factory.py tests/channels/test_channel_plugins.py -q` on the patched upstream checkout → **53 passed** (6 + 10 + 37).
- Full `pytest tests/channels -q` with all channel dependencies installed → **233 passed**, 0 failed, 5 warnings (17.87 s). Without optional SDKs the same tree gave 154 passed / 2 failed / 4 skipped (missing `nh3`, `python-telegram-bot`), confirming those failures were environmental.
- `ruff check` on changed upstream files → all checks passed.
- Negative guard tests (temporary locks): `local_version == public 0.5.0` refused; patch SHA-256 mismatch refused; `PENDING` patch SHA refused (exit 1 each) — see `patch-builder/logs/guard-*.err`.
- Clean-venv generic smoke with an unrelated demo entry-point package (no NanoCA): `nanobot --version` → `nanobot v0.5.0+nanoca.1`; `discover_plugins()` includes `demoext`; `ChannelManager(..., runtime_services=…)` constructs it through `ChannelPlugin.factory` with the injected service; `nanobot plugins list` shows it — `patch-builder/logs/smoke-*.log`.
- P1-03 fail-closed checks: tampered uv pin and mismatched `NANOCA_BUILD_PYTHON` both exited `1` before fetch/build — [`p1-negative-toolchain.log`](p1-negative-toolchain.log).

## 4. Build provenance and artifact hashes

| Item | Value |
| --- | --- |
| Upstream repository / tag / commit | `https://github.com/HKUDS/nanobot` / `v0.5.0` / `55265dcede0f97d79f2c68ad61aaa6164d4fe9b3` (tag verified to resolve to this commit) |
| Distribution / public version / local version | `nanobot-ai` / `0.5.0` / `0.5.0+nanoca.1` |
| Patches applied (order, SHA-256) | `0001` `91f2ad33038bbdbb849d094ba5c6bc751ba100169030651a2ec5d0dde75644e3`; `0002` `e795dcbd1cf07e3c3b74cdc51df895d5d899a47845bace14fa674ee0cf8c4378`; `0003` `073d30a065d4cc3b969082172a68956645806e984f07a3f84a6ace76beb8ed96` |
| Per-patch `git apply --check` / `git apply` exits | `0/0`, `0/0`, `0/0` on both platforms; every hash equals the lock value and `series` order |
| Toolchain (locked = actual) | Python `3.12.13`, uv `0.13.10`, Hatchling `1.33.0`, plus pinned build env (`filelock 4.6.0`, `loguru 0.8.0`, `packaging 26.4`, `pathspec 1.1.1`, `pluggy 1.7.0`, `tomlkit 0.15.3`, `trove-classifiers 2026.9.21.13`; Windows-only `colorama 0.4.6`, `win32-setctime 1.2.1`). Recorded in every `build-manifest.json` `toolchain` section; build uses `--no-build-isolation` in the verified toolchain venv. |
| Windows build manifests | [`windows/build-manifest.json`](windows/build-manifest.json) (`built_at` 2026-12-15T07:23:25Z), [`ci/windows/build-manifest.json`](ci/windows/build-manifest.json) (`built_at` 2026-12-15T07:22:10Z) |
| Linux build manifests | [`linux/build-manifest.json`](linux/build-manifest.json) (`built_at` 2026-12-15T07:24:13Z), [`ci/ubuntu/build-manifest.json`](ci/ubuntu/build-manifest.json) (`built_at` 2026-12-15T07:21:53Z) |
| Windows wheel | `nanobot_ai-0.5.0+nanoca.1-py3-none-any.whl`, SHA-256 `746a9c2f077dbac1d65067eeed2e3df411ad977381231bba8c561f035c159960` |
| Linux wheel (local + CI) | `nanobot_ai-0.5.0+nanoca.1-py3-none-any.whl`, SHA-256 `b529aedcc8238ecfc9040e84fcc89d7d6da9720178977d9aca8041e4b521b968` |
| Wheel content checks (both) | contains `nanobot/channels/{registry,context,plugin,manager,__init__}.py`, `licenses/LICENSE`, `licenses/THIRD_PARTY_NOTICES.md`; filename matches lock; metadata `Name=nanobot-ai`, `Version=0.5.0+nanoca.1` |
| Build source handling | fresh checkout of the pinned commit created under the external build root; patches applied there; `pyproject.toml` version rewritten to the lock's local version in that temporary checkout only; `NANOBOT_SKIP_WEBUI_BUILD=1`; repository never contains upstream source |

Build determinism observation (honest record, updated for P1-03): under the exact toolchain
lock, the Windows wheel SHA-256 was reproduced byte-identically by the P1 local build, the CI
Windows build and the pre-remediation builds (`746a9c2f…`). The Linux wheel SHA-256
`b529aedc…` was reproduced by the P1 local build and the CI Ubuntu build, matching the
pre-remediation gate artifact; the earlier patch-builder Linux build (which ran before the
toolchain was locked) had a different hash (`37f68c86…`) and remains recorded in
[`patch-builder/`](patch-builder/). The wheel is pure-Python (`py3-none-any`); each build
verified `METADATA` `Version=0.5.0+nanoca.1` and the same patched modules and patch hashes.
No claim is made that the Windows and Linux wheels are byte-identical. The recorded SHA-256
is the artifact actually exercised by that verification run; source provenance is fixed by
the pinned commit plus the three patch SHA-256 values. Wheels are not committed to the
repository.

## 5. Test results

### 5.1 NanoCA test suite (51 tests)

`python -m pytest tests -q -rs -p no:cacheprovider` → **51 passed, 0 skipped** on both local
platforms (Windows 14.90 s; Linux 16.45 s) and in CI (Ubuntu 3.31 s; Windows 4.89 s).
Breakdown by file (`--collect-only`):

| File | Tests | Covers |
| --- | --- | --- |
| `tests/test_channel_fixture_discovery.py` | 5 | entry-point + built-in discovery, `enabled_names` filter, descriptor targets, dependency-free plugin module |
| `tests/test_channel_fixture_runtime.py` | 6 | factory/context load via `ChannelManager`, start/stop lifecycle, status, async CM, outbound dispatch, explicit `config_path` isolation |
| `tests/test_executor_injection.py` | 9 | `runtime_services={"executor": …}` injection/transform on bus, passthrough default, validation, isolation |
| `tests/test_builtin_channel_regression.py` | 8 | built-in descriptors + runtime loading, no vendored upstream, retained license/notices, pinned installed version, patched API surface, shim purity |
| `tests/test_integration_path.py` | 14 | probe structure/verdicts/cleanup, installed `nanoca_fixture` discovery, synthetic baseline/patched verdict derivation, shim POC, public-surface guard |
| `tests/test_upstream_lock.py` | 6 | exact pin, **exact toolchain pins + pyproject alignment**, series + SHA-256, retained license/provenance, no vendored upstream + exact dependency, installed distribution check |
| `tests/test_public_paths.py` | 3 | scanner detects local path shapes, sanitizer emits stable placeholders, tracked tree has no leaks |

No `SKIPPED` items in the NanoCA suite.

### 5.2 Upstream channel regression (108 tests)

Run from a copy of the patched upstream `tests/` against the **installed patched wheel**
in a venv that does **not** have NanoCA installed (so built-in discovery is not affected by
the external `nanoca_fixture` entry point), with `HOME`/`TMP` redirected and the locked
Python 3.12.13 + `lark-oapi 1.9.0`:

- Selectors: `test_channel_plugins.py`, `test_base_channel.py`, `test_channel_contracts.py`, `test_channel_manager_{compaction_notices,concurrency,delta_coalescing,hot_reload,reasoning}.py`, plus the new `test_channel_entry_points.py` and `test_channel_factory.py` (10 files).
- Result: **108 passed, 0 failed, 0 skipped** on local Windows (14.35 s), local Linux (10.08 s), CI Ubuntu (5.27 s) and CI Windows (7.86 s).
- Logs: `windows/logs/14d-upstream-regression.log`, `linux/logs/14d-upstream-regression.log`, `ci/*/logs/14d-upstream-regression.log`.

Supplementary evidence from patch-builder (fresh patched source, all channel SDKs via
`scripts/install_channel_dependencies --all-channels`, `HOME` redirected; historical, not
re-run during P1): `tests/channels` full directory → **233 passed**, 0 failed, 5 warnings;
targeted 3 files → 53 passed; `ruff check` clean. Logs under
[`patch-builder/logs/`](patch-builder/logs/).

## 6. Integration-path probe (baseline vs post-patch)

Full analysis and check definitions: [`docs/integration-path-analysis.md`](../integration-path-analysis.md).
Probe evidence committed under [`probe/baseline/`](probe/baseline/) and
[`probe/postpatch/`](probe/postpatch/) (historical; paths shown as placeholders and JSON
hashes recomputed — see [`probe/README.md`](probe/README.md)); the final gate probes are
[`windows/probe-final.json`](windows/probe-final.json),
[`linux/probe-final.json`](linux/probe-final.json),
[`ci/ubuntu/probe-final.json`](ci/ubuntu/probe-final.json) and
[`ci/windows/probe-final.json`](ci/windows/probe-final.json).

| Verdict | Baseline (public `0.5.0`) | Post-patch (`0.5.0+nanoca.1`, prebuild) | Gate final (Windows) | Gate final (Linux) | Gate final (CI Ubuntu/Windows) |
| --- | --- | --- | --- | --- | --- |
| `PUBLIC_EXTENSION` | `true` | `true` | `true` | `true` | `true` / `true` |
| `EXTERNAL_CHANNEL_DISCOVERY` | `false` | `true` | `true` | `true` | `true` / `true` |
| `DI_CONTRACT` | `false` | `true` | `true` | `true` | `true` / `true` |
| `RUNTIME_LOADING` | `false` | `true` | `true` | `true` | `true` / `true` |
| `SHIM_PARTIAL_CAPABILITY` | `true` | `true` | `true` | `true` | `true` / `true` |
| `SHIM_SUFFICIENT` | `false` | `false` | `false` | `false` | `false` / `false` |
| `PATCH_PRESENT` | `false` | `true` | `true` | `true` | `true` / `true` |
| `PATCH_REQUIRED` | `true` | `false` | `false` | `false` | `false` / `false` |
| `ZERO_PATCH_POSSIBLE` | `false` | `false` | `false` | `false` | `false` / `false` |
| Check statuses | 6 PASS / 7 FAIL | 11 PASS / 2 FAIL | 11 PASS / 2 FAIL | 11 PASS / 2 FAIL | 11 PASS / 2 FAIL |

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
- **Cross-platform finding 1 (fixed earlier):** Git for Windows had `core.autocrlf=true`, so
  `LICENSE`, `THIRD_PARTY_NOTICES.md` and the archived README were initially checked out as
  CRLF; the first Linux gate run failed `license.retained` because the lock recorded those
  CRLF hashes. Commit `d3caa4dc851a65f87afb72b8cbb24f48b91d0868` pins `LICENSE`,
  `THIRD_PARTY_NOTICES.md`, `*.md`, `*.lock`, `*.sh`, `patches/nanobot/series` to LF in
  `.gitattributes` (`*.patch` is `-text`, preserving exact bytes for SHA-256 and `git apply`),
  records the canonical LF hashes, and refreshes the working tree.
- **Cross-platform finding 2 (P1-01):** evidence line endings are now pinned to LF for
  `*.json`, `*.yml`, `docs/verification/{windows,linux,ci}/**`, the UTF-8 probe `.txt` files
  and `p1-negative-toolchain.log`; UTF-16LE legacy artifacts are excluded from those rules
  (Windows fetch logs carry a `-text` override; committed copies are UTF-8). Historical probe
  JSON hashes were recomputed over the sanitized LF blobs and verified on committed blobs
  and a fresh Linux clone. Legacy UTF-16LE patch-builder logs and two probe artifacts remain
  UTF-16LE and were sanitized in place. See [`p1-remediation.md`](p1-remediation.md).
- **Cross-platform finding 3 (P1-03):** Hatchling had resolved to different versions on
  Windows and the WSL environment (1.33.0 vs 1.32.4) and was not recorded in manifests; the
  build now uses a dedicated exact toolchain venv and fails closed on any mismatch, and the
  WSL mirror lacked `filelock 4.6.1` (unified on 4.6.0). Both platforms were re-run and
  reproduced the recorded wheel hashes.
- `nanoca verify-pin` verifies that `nanobot` is imported from the installed distribution
  (not a repository copy), that the installed `nanobot-ai` version equals `0.5.0+nanoca.1`,
  that no vendored upstream tree or `.gitmodules` exists, that the `nanoca_fixture` entry
  point is registered, and (new) that the lock's exact toolchain pins are present. Its
  import-boundary check also caught an early CI configuration where evidence lived inside
  the checkout; CI now keeps evidence/build roots outside the repository.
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
| GitHub Actions execution | **PASS** (was `NOT_RUN` before P1-02) | Minimal workflow added; run [49487288200](https://github.com/odango-chan/nanoca/actions/runs/49487288200) on `3e933a089` is PASS on Ubuntu and Windows with 0 failed jobs. Earlier failed attempts are documented in [`ci/README.md`](ci/README.md). |

## 9. Evidence index

| Path | Contents |
| --- | --- |
| [`windows/verify-summary.json`](windows/verify-summary.json) | machine summary for the local Windows gate: 22 steps/exit codes, environment, git head/status, locked/actual toolchain, wheel hash/content checks, smoke facts, test counts, patch statuses, public-path scan |
| [`windows/logs/`](windows/logs/) | raw logs for all 22 Windows gate steps |
| [`windows/build-manifest.json`](windows/build-manifest.json), [`windows/build-logs/`](windows/build-logs/) | pin/checkout/patch/wheel manifest (with locked/actual toolchain) and raw fetch/apply/build/toolchain logs |
| [`windows/verify-pin.json`](windows/verify-pin.json), [`windows/probe-final.json`](windows/probe-final.json) | pin verification report (13 checks) and probe JSON from the gate venv |
| [`linux/…`](linux/) | same set for the local Linux gate (fresh clone at `3e933a0`): summary, 22 step logs, build manifest/logs, verify-pin, probe |
| [`ci/ubuntu/`](ci/ubuntu/), [`ci/windows/`](ci/windows/), [`ci/README.md`](ci/README.md) | GitHub Actions run 49487288200 evidence (same summaries/logs/manifests, sanitized) and run/iteration record |
| [`probe/baseline/`](probe/baseline/), [`probe/postpatch/`](probe/postpatch/), [`probe/README.md`](probe/README.md) | historical probe-only evidence: JSON reports (13 checks + verdicts), raw stdout/stderr, environment, commands, summaries, `installed-facts.txt`, `nanobot plugins list` output, integration-path pytest log; placeholders + recomputed JSON hashes |
| [`patch-builder/`](patch-builder/) | historical supplementary upstream evidence: final build manifests (Windows/Linux), full `tests/channels` 233-passed log, targeted 53-passed logs, clean-venv smoke log, negative guard outputs; [`README.md`](patch-builder/README.md) notes UTF-16LE/sanitization |
| [`p1-remediation.md`](p1-remediation.md), [`p1-public-path-audit.json`](p1-public-path-audit.json), [`p1-negative-toolchain.log`](p1-negative-toolchain.log) | P1-01 before/after audit and history rewrite; P1-02 CI record; P1-03 toolchain lock rationale, enforcement and fail-closed checks |

## 10. Reproduce

```powershell
# Windows (from a clean checkout of the branch; evidence/build roots outside the repo)
$env:NANOCA_BUILD_ROOT = "$env:TEMP\nanoca-verify-build"
$env:NANOCA_EVIDENCE_DIR = "$env:TEMP\nanoca-verify-evidence"
python scripts/verify.py
```

```sh
# Linux / WSL (from a clean checkout of the branch; evidence/build roots outside the repo)
NANOCA_BUILD_ROOT="${TMPDIR:-/tmp}/nanoca-verify-build" \
NANOCA_EVIDENCE_DIR="${TMPDIR:-/tmp}/nanoca-verify-evidence" \
sh scripts/verify.sh
```

`--build-root` / `--evidence-dir` may be passed instead of the environment variables. If
unset, the gate defaults to the system temp directory (evidence and build roots outside the
repository). CI (`.github/workflows/stage-a-verify.yml`) runs the same wrappers with both
roots under `runner.temp` on Ubuntu and Windows.

The gate fails closed on: a patch-hash/lock mismatch or patch series mismatch; a toolchain
version mismatch (uv, locked Python, build venv package set, build-manifest toolchain,
installed venv/upstream toolchain); a public-path scan finding in tracked files; a wheel
version mismatch; a missing external entry point; a missing factory/runtime-services
contract; a fallback to the public distribution; or a dependency inconsistency.
