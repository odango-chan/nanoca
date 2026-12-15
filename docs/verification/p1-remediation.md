# NanoCA Stage A — P1 remediation record

This record covers the three P1 items only: public-path cleanup (P1-01), the minimal
two-platform GitHub Actions CI (P1-02), and the exact build-toolchain lock (P1-03).
Stage A architecture, patch design and the integration-path analysis are unchanged.

| Item | Value |
| --- | --- |
| Repository / branch / PR | `odango-chan/nanoca` / `stage-a/out-of-tree-adapter` / PR #2 (Draft, OPEN) |
| Base | `origin/main` = `8c5977adba97f01c64cd9fefb64fb119a265615a` (PR #1 merge; unchanged, no rewrite) |
| Baseline head before P1 remediation | `bbdc844778699dec83c0c6d96b1d0647452c734a` |
| Verified code/toolchain commit | `3e933a089395c777c88b230210a1a2d657ad211f` (clean tree; local Windows/Linux gates and CI run #3) |
| CI run on the verified commit | <https://github.com/odango-chan/nanoca/actions/runs/49487288200> — Ubuntu PASS, Windows PASS, 0 failed jobs |
| Evidence/record commit | the commit that adds this record and refreshes `docs/verification/` (docs/evidence only; PR head) |
| Final PR state | OPEN, Draft, not merged, no Ready/tag/release |

The follow-up evidence/record commit contains no code or script changes; GitHub Actions
re-runs the same gate on it and the result is visible in the PR checks for the final head.

---

## 1. P1-01 — public verification material path cleanup

### 1.1 Before scan

Scanner: [`scripts/check_public_paths.py`](../../scripts/check_public_paths.py) with its
strict generic path-shape patterns, scanning every blob of every commit in
`origin/main..bbdc84477869` (UTF-8 and BOM-marked UTF-16LE files, so the legacy
patch-builder logs were included) plus commit messages. At audit time, additional literal
terms were supplied for the local account identifier and legacy local evidence-directory
names. Those literal values are intentionally **not** stored in this public repository; the
committed machine-readable result is [`p1-public-path-audit.json`](p1-public-path-audit.json).

| Old commit | Subject | Files | Pattern hits |
| --- | --- | --- | --- |
| `2a810dfb3d02` | refactor(nanoca): remove tracked Nanobot upstream source for out-of-tree Stage A | 0 | 0 |
| `933272c30559` | feat(nanoca): out-of-tree adapter, pinned upstream lock, minimal generic patches | 1 | 9 |
| `c4eb13ddbf60` | fix(nanoca): pin LF for retained license/provenance files and hash canonical blobs | 1 | 9 |
| `617d1021d389` | docs(nanoca): add integration analysis, delivery report and Windows/Linux verification records | 75 | 515 |
| `bbdc84477869` | docs(nanoca): correct build-determinism note in verification record | 75 | 515 |

Commit-message hits: **0** in all five commits. The 515 hits at head decompose into **209
generic path-shape matches** (127 Windows profile paths, 69 POSIX home paths, 5 macOS-style
user paths, 5 local file URIs, 3 WSL Windows-mount paths) and **306 audit-term hits**
(account identifier / legacy local directory names). The 75 affected files are:

| Area | Files |
| --- | --- |
| `docs/verification/linux/` (logs, build-logs, manifest, summaries, probe) | 26 |
| `docs/verification/windows/` (same set) | 26 |
| `docs/verification/probe/` (baseline + postpatch evidence) | 11 |
| `docs/verification/patch-builder/` (manifests, build log, UTF-16 logs) | 10 |
| `docs/integration-path-analysis.md` | 1 |
| `docs/verification/stage-a.md` | 1 |
| **Total** | **75** |

The complete per-commit path list is in [`p1-public-path-audit.json`](p1-public-path-audit.json).

### 1.2 Sanitization and history rewrite

Stable placeholders were used throughout the historical evidence:

| Placeholder | Meaning |
| --- | --- |
| `$WORKSPACE` | repository checkout root |
| `$BUILD_ROOT` | external build root (checkout + patch + wheel + build logs) |
| `$EVIDENCE_ROOT` | evidence directory (gate logs, summaries, probe, probe/prebuild evidence roots) |
| `$HOME` | user profile / home root |
| `$TEMP` | temporary directory |
| `$USER` | bare local account identifier (fallback) |

The old workspace roots (Windows workspace, WSL workspace and the Linux clone) were mapped
to `$WORKSPACE`; build roots to `$BUILD_ROOT`; probe/evidence/prebuild roots to
`$EVIDENCE_ROOT`; user-profile and temporary roots to `$HOME`/`$TEMP`. Path separators
(backslash, forward slash, escaped JSON backslashes and local file URIs) were all matched.

Because the leaked material was in blobs of earlier commits, a new "delete" commit would not
have removed it from the public PR history. The five PR-branch commits were therefore
replayed with sanitized blobs; commit metadata (author, committer, dates, message) was
preserved. A local backup branch (`backup/stage-a-pre-p1`) was created for the audit and was
never pushed. The rewrite mapping:

| Old commit (before remediation head `bbdc844`) | Rewritten commit |
| --- | --- |
| `2a810dfb3d024eb3daedaf115060edad532675e4` | `481df3503997f7ae3e98709634105cd51d169a0a` |
| `933272c30559972726439add64b4dfd8e886d3f9` | `f38cbdb4bb9edbc47fc07d17be8ed6edbcc53e18` |
| `c4eb13ddbf604dfd3ceceec3044e6f6f80edec4a` | `d3caa4dc851a65f87afb72b8cbb24f48b91d0868` |
| `617d1021d389ec1b9e36eb9ec4c63c7eda596f3c` | `cfbae4776ad12a3508a3d6ccba7bb0c243ff132c` |
| `bbdc844778699dec83c0c6d96b1d0647452c734a` | `ac97ae8c41f2896c06b03aaddb8a48ef5eca442c` |

The sanitized commits are `481df3503`, `f38cbdb4b`, `d3caa4dc8`, `cfbae4776`, `ac97ae8c4`.
Document and evidence references to the old commit SHAs were mapped to the rewritten
equivalents in the same rewrite (for example the probe `repo_head` recorded at
`2a810dfb3` now reads `481df3503`). The branch was force-pushed with `--force-with-lease`
against the exact old head. Before rewriting, PR #2 had **0 comments, 0 reviews and 0
review requests**, so no reviewer work was invalidated. `main` and PR #1 history were not
touched.

Residual caveat (reported honestly): GitHub may keep unreachable old commit objects and
force-push metadata accessible by exact SHA until its storage is garbage-collected. The old
commits are no longer reachable from the branch, PR head, `origin/main` or any clone; no
local path material exists in the rewritten history or the working tree. The local backup
branch was not pushed.

P1-01 hardening added on top of the sanitized history:

- [`scripts/check_public_paths.py`](../../scripts/check_public_paths.py): generic scanner and
  evidence sanitizer. Its path patterns are assembled at runtime so the scanner source does
  not contain a literal local-path prefix and does not flag itself even under looser scans.
- `scripts/verify.py` runs the tracked-file scan on every gate run (step `public-path-scan`)
  and records `checks.publicPaths`; it sanitizes step logs, summaries, probe JSON,
  verify-pin JSON and copied build logs/manifests before writing evidence.
- [`tests/test_public_paths.py`](../../tests/test_public_paths.py) exercises detection,
  placeholder replacement and the tracked-tree hygiene check.
- `.gitattributes` pins `*.json`, `*.yml`, `docs/verification/{windows,linux,ci}/**`, the
  UTF-8 probe `.txt` files and `p1-negative-toolchain.log` to LF so recorded hashes match
  fresh checkouts; UTF-16LE artifacts are excluded and Windows fetch logs carry a `-text`
  override.

### 1.3 Evidence integrity after sanitization

- **Probe JSON hashes were recomputed** because sanitization changed the JSON bytes. The
  original recorded values were hashes of the run-time Windows working-tree copies (CRLF);
  the committed blobs are LF. The sanitized LF blobs now hash to the values recorded in
  `env.txt`/`commands.txt` and in the integration analysis, and were verified against the
  committed blobs and a fresh Linux clone:

  | Artifact | Before (run-time CRLF copy) | After (sanitized LF blob) |
  | --- | --- | --- |
  | `probe-baseline.json` | `E5DAC6C7B228E8F4A9945922C2C27B72456386A9CE03F223695D2236971A60BB` | `3C3425D71C8903D5417B8710F21847EEACCBD46B9837FD281473CEBFE37A1D3E` |
  | `probe-postpatch.json` | `6FFE47D4AFFF21D06F95CE9E93A7CFE3429EA00194FA77CA44E10A50C45CC83E` | `E93A09381D5F1F20A972D55B436DF9A356A1049A8D6294D3928A9E110082504F` |
  | `probe.py` / `shim.py` hashes | unchanged | unchanged |

- **Unchanged**: upstream commit, three patch SHA-256 values and patch bytes, Windows wheel
  SHA-256 (`746a9c2f…`), Linux wheel SHA-256 (`b529aedc…`), OS and tool versions, exit codes,
  test counts, and every `NOT_RUN` item. The historical patch-builder wheel hashes and logs
  remain in [`patch-builder/`](patch-builder/).
- **Legacy UTF-16LE artifacts** — `patch-builder/logs/` (three `guard-*.err` and five
  pytest/smoke `.log` files) and `probe/postpatch/{installed-facts.txt,nanobot-plugins-list.log}`
  — were sanitized in place while preserving UTF-16LE encoding; they still decode and contain
  the same commands, exit codes and test counts. Windows PowerShell 5.1 also writes fetch
  diagnostics as UTF-16LE in the build root; committed fetch logs were normalized to UTF-8
  and carry a `-text` override so EOL conversion can never touch them.
- The historical probe evidence in [`probe/`](probe/) records its original run commands and
  environment with placeholders; it is a record of the implementation-time probe, not a
  re-run. The refreshed gate probe results are in [`windows/probe-final.json`](windows/probe-final.json),
  [`linux/probe-final.json`](linux/probe-final.json), [`ci/ubuntu/probe-final.json`](ci/ubuntu/probe-final.json)
  and [`ci/windows/probe-final.json`](ci/windows/probe-final.json).

### 1.4 After scan

| Scope | Result |
| --- | --- |
| History `origin/main..3e933a089` (8 commits) | **0 files, 0 matches**, commit messages 0 |
| Working tree / `HEAD` at the verified commit | **0 files, 0 matches** |
| Gate `public-path-scan` on local Windows | 134 files scanned, **0 findings** |
| Gate `public-path-scan` on local Linux | 134 files scanned, **0 findings** |
| Gate `public-path-scan` on CI Ubuntu | 134 files scanned, **0 findings** |
| Gate `public-path-scan` on CI Windows | 134 files scanned, **0 findings** |

The C6 commit (`211352664`) briefly contained regex literals in the scanner source (not
actual paths); that was fixed in C6b (`83c8e548f`) by assembling the patterns at runtime.
The final strict history scan (including account/local-dir audit terms) is clean for all
commits, including `211352664`. The audit JSON is
[`p1-public-path-audit.json`](p1-public-path-audit.json).

---

## 2. P1-02 — minimal GitHub Actions CI

Workflow: [`.github/workflows/stage-a-verify.yml`](../../.github/workflows/stage-a-verify.yml).

- Trigger: `pull_request` (`opened`, `synchronize`, `reopened`, `ready_for_review`) and
  `workflow_dispatch`. Draft PRs are verified on every push. `concurrency` cancels superseded
  runs for the same head.
- Permissions: `contents: read` only; no secrets, no write scopes, no publish/tag/release/
  auto-merge steps. The workflow only checks out the PR head, installs the driver Python and
  uv, runs the existing `scripts/verify.sh` / `scripts/verify.ps1`, and uploads the
  sanitized evidence artifact. It does **not** publish PyPI packages, create releases, tag,
  modify `main`, auto-merge, or request repository write permissions.
- Runner matrix: `ubuntu-latest` and `windows-latest` (fail-fast false).
- The gate itself creates and verifies the locked Python 3.12.13 toolchain from
  `upstream/nanobot.lock`; CI installs a Python 3.12 **driver** (GitHub's toolcache does not
  provide exact 3.12.13 for Windows 2025) and exact uv 0.13.10. A locked-toolchain mismatch
  still fails closed in the gate.
- Evidence and build roots are under `runner.temp`, outside the checkout, so `verify-pin`'s
  "installed nanobot is not inside the repository" guard is meaningful.
- Coverage (all inside the reused gate): toolchain/upstream lock checks, patch SHA-256 and
  `git apply --check`/`git apply`, upstream checkout, upstream wheel build, clean venv with
  locked Python, patched-wheel install, NanoCA editable install, `uv pip check`, verify-pin,
  smoke/import checks, key CLI checks (`nanobot --version/--help/plugins list`, `nanoca
  version`), NanoCA tests, Nanobot channel regression, public-path scan, probe, and evidence
  sanitization.

### 2.1 Run history (transparent iteration)

| Run | Commit | Ubuntu | Windows | Note |
| --- | --- | --- | --- | --- |
| [49485736065](https://github.com/odango-chan/nanoca/actions/runs/49485736065) | `211352664` | FAIL | FAIL | Ubuntu: evidence dir inside checkout made verify-pin's import-boundary check fail. Windows: `setup-python` has no exact 3.12.13 for Windows 2025. |
| [49486518531](https://github.com/odango-chan/nanoca/actions/runs/49486518531) | `83c8e548f` | **PASS** | FAIL | Windows: Windows PowerShell 5.1 launched from a `pwsh` parent could not resolve `Get-FileHash`; fixed by computing SHA-256 with .NET in the build script. |
| [49487288200](https://github.com/odango-chan/nanoca/actions/runs/49487288200) | `3e933a089` | **PASS** | **PASS** | Verified commit. Failed Jobs: **0**. |

Final successful run: <https://github.com/odango-chan/nanoca/actions/runs/49487288200>

| Platform | Job | Result | Time (UTC) | Job URL |
| --- | --- | --- | --- | --- |
| Ubuntu | Verify Ubuntu | **PASS** | 2026-12-15T07:21:48Z–07:22:19Z | <https://github.com/odango-chan/nanoca/actions/runs/49487288200/job/152345022110> |
| Windows | Verify Windows | **PASS** | 2026-12-15T07:21:49Z–07:23:08Z | <https://github.com/odango-chan/nanoca/actions/runs/49487288200/job/152345021516> |

The earlier two failed runs are historical attempts that were fixed before the verified
commit; the run on the verified commit and on the final docs/evidence head are the relevant
results. Their artifacts were downloaded and committed under [`ci/`](ci/) (sanitized; see
[`ci/README.md`](ci/README.md)). Both CI artifacts were scanned and contain no local paths.

CI results on the verified commit:

- 22/22 gate steps `PASS` on both platforms (including the public-path scan).
- NanoCA tests: **51 passed**, 0 failed, 0 skipped (Ubuntu 3.31 s; Windows 4.89 s).
- Upstream channel regression: **108 passed**, 0 failed, 0 skipped (Ubuntu 5.27 s; Windows 7.86 s).
- `nanoca verify-pin`: **13/13 PASS** both.
- `nanobot plugins list`: exit 0, shows `nanoca_fixture`.
- Probe: 11 PASS / 2 FAIL (same two known residuals) both.
- Wheel SHA-256: Windows `746a9c2f…`, Ubuntu `b529aedc…` (same as local and previous evidence).
- Public-path scan: 134 tracked files, 0 findings both.
- Artifacts: `stage-a-evidence-Ubuntu`, `stage-a-evidence-Windows` (summaries, verify-pin,
  probe, build manifest, step logs, build logs); committed copies under
  [`ci/ubuntu/`](ci/ubuntu/) and [`ci/windows/`](ci/windows/).

---

## 3. P1-03 — exact build-toolchain lock

### 3.1 Prior state and unified choice

The pre-remediation build manifests recorded Python `"3.12"` (a request, not an exact
version; the clean venvs actually used 3.12.13), `uv 0.13.10`, and did not record Hatchling.
The upstream build-system allowed floating versions (`hatchling`, `filelock>=3.25.2`,
`loguru>=0.7.3,<1.0.0`), and the local uv caches showed different resolved Hatchling builds
(1.33.0 on Windows, 1.32.4 on the WSL Linux environment). This was a real cross-platform
toolchain drift.

The unified lock is **Python 3.12.13, uv 0.13.10, Hatchling 1.33.0**, with the full build
environment pinned in [`upstream/nanobot.lock`](../../upstream/nanobot.lock) `[toolchain]`:

| Scope | Package | Locked version |
| --- | --- | --- |
| Toolchain | Python | `3.12.13` |
| Toolchain | uv | `0.13.10` |
| Build (`[toolchain.build]`) | hatchling | `1.33.0` |
| Build | filelock | `4.6.0` |
| Build | loguru | `0.8.0` |
| Build (Hatchling transitive) | packaging | `26.4` |
| Build (Hatchling transitive) | pathspec | `1.1.1` |
| Build (Hatchling transitive) | pluggy | `1.7.0` |
| Build (Hatchling transitive) | tomlkit | `0.15.3` |
| Build (Hatchling transitive) | trove-classifiers | `2026.9.21.13` |
| Build (`[toolchain.build.windows]`) | colorama | `0.4.6` |
| Build (`[toolchain.build.windows]`) | win32-setctime | `1.2.1` |
| Verification | pytest | `9.2.0` |
| Verification | pytest-asyncio | `1.5.0` |
| Verification | lark-oapi | `1.9.0` |

`filelock` is pinned to `4.6.0` rather than `4.6.1`: `4.6.1` was not available on the WSL
environment's configured package mirror (`4.6.0` is on both PyPI and that mirror). In line
with the task requirement to choose one unified version and re-run both platforms, both
platforms were rebuilt and re-verified with `4.6.0`. `pyproject.toml` now pins
`build-system.requires = ["hatchling==1.33.0"]` and dev extras
`pytest==9.2.0`, `pytest-asyncio==1.5.0`.

### 3.2 Enforcement (fail closed)

- `nanoca/bootstrap/lock.py` parses `[toolchain]` into a `ToolchainLock` dataclass, requires
  exact `X.Y[.Z…]` versions for every entry, and requires the `hatchling`/`filelock`/`loguru`
  build requirements.
- `scripts/build-upstream-wheel.{ps1,sh}`:
  1. checks `uv --version` equals `[toolchain].uv` before doing any work;
  2. creates `<build-root>/toolchain-venv` with `uv venv --python <locked Python> --clear`;
  3. verifies the actual interpreter version equals the lock;
  4. installs the exact pinned build requirements (`uv pip install -r ...`);
  5. compares the exact installed package set/versions against the lock and fails on any
     missing/unexpected/mismatched package;
  6. builds with `uv build --wheel --no-build-isolation --python <toolchain-venv python>`, so
     the upstream build back end runs against exactly the pinned Hatchling environment (the
     upstream pyproject's unpinned build requirements are never resolved);
  7. records locked/actual Python, uv and every build requirement in the build manifest
     `toolchain` section.
  - `NANOCA_BUILD_PYTHON`, if set, must equal `[toolchain].python`; a mismatch fails before
    fetch/build. `--python-version` was removed from `verify.py`.
- `scripts/verify.py` checks the uv version, verifies the build manifest's `toolchain`
  section against the lock, checks the actual installed Python/pytest/pytest-asyncio in the
  clean venv and Python/lark-oapi in the upstream-regression venv, and records all of it in
  `verify-summary.json`.
- `nanoca verify-pin` gained a `lock.toolchain` check (13 checks now) and
  `tests/test_upstream_lock.py` asserts the exact pins and the `pyproject.toml` alignment.
- Fail-closed checks were exercised locally: a tampered uv pin and a mismatched
  `NANOCA_BUILD_PYTHON` override both exited `1` before fetch/build — see
  [`p1-negative-toolchain.log`](p1-negative-toolchain.log). During finalization, a temporary
  `filelock==4.6.1` pin on the WSL mirror also failed closed with "No solution found" and
  exit 1, prompting the unified `4.6.0` choice.

### 3.3 Build result and preserved hashes

- New build command (recorded in both manifests):
  `NANOBOT_SKIP_WEBUI_BUILD=1 uv build --wheel --no-build-isolation --python 3.12.13 --out-dir $BUILD_ROOT/wheel-out $BUILD_ROOT/upstream-src/nanobot-v0.5.0`.
- The rebuilt wheels **reproduced the previously recorded hashes on both platforms**:
  Windows `746a9c2f077dbac1d65067eeed2e3df411ad977381231bba8c561f035c159960` (2,493,558 bytes),
  Linux `b529aedcc8238ecfc9040e84fcc89d7d6da9720178977d9aca8041e4b521b968` (2,493,555 bytes).
  No claim is made that the two platform wheels are byte-identical; each platform's hash is
  recorded from its own build. The previous hashes in `patch-builder/` evidence are preserved.
- Manifests (local/CI, both platforms) record `toolchain.python` locked=actual=`3.12.13`,
  `toolchain.uv` locked=actual=`0.13.10`, and every build requirement locked=actual; the
  actual build environment is 8 packages on Linux and 10 on Windows (the two extra are
  loguru's Windows-only dependencies).
- Final gate results: 22/22 steps, 51/51 NanoCA tests, 108/108 upstream regression, 13/13
  verify-pin, 0 skipped, 0 new failures; no unexplained skips.

---

## 4. Final status and residual items

| Platform | Local gate | CI run #3 | Wheel SHA-256 | NanoCA tests | Upstream regression | verify-pin |
| --- | --- | --- | --- | --- | --- | --- |
| Windows 11 (local) | PASS, 22/22 | PASS (Verify Windows) | `746a9c2f…` | 51 passed / 0 skipped | 108 passed / 0 skipped | 13/13 |
| Linux (WSL2, local fresh clone) | PASS, 22/22 | PASS (Verify Ubuntu) | `b529aedc…` | 51 passed / 0 skipped | 108 passed / 0 skipped | 13/13 |

- **P1-01**: resolved. History rewritten on the feature branch only; before 75 files/515 hits
  (209 generic + 306 audit terms), after 0/0 across all commits and 134 tracked files in the
  gate; evidence hashes/commands/counts preserved as described above. Residual: GitHub may
  retain unreachable old objects by SHA until garbage collection.
- **P1-02**: resolved. Minimal verification-only workflow; final run #3 on verified commit
  `3e933a089` is PASS on Windows and Ubuntu with 0 failed jobs; artifacts/logs committed under
  `ci/`. The final docs/evidence head is re-verified by the same workflow (PR checks).
- **P1-03**: resolved. Exact toolchain pinned in the lock and enforced by build scripts,
  verify gate, verify-pin and tests; manifests record locked/actual values; wheel hashes
  preserved.
- **NOT_RUN**: unchanged from [`stage-a.md` §8](stage-a.md#8-not_run-items-explicit):
  full `nanobot gateway` process start, `channels status/login`/onboarding/WebUI, live model
  or SBI traffic, Stage B, future zero-patch proof, and merge/Ready/tag/release/visibility
  changes. The former "GitHub Actions execution: NOT_RUN" row is now **PASS** (see §2).
- **AT-NB-01-E**: the required conditions (Windows + Ubuntu build/install/core tests PASS and
  0 failed CI jobs) are evidenced. Formal acceptance remains the Owner's independent decision;
  this record does not claim it.
- **Not in scope / left for later**: Build Root boundary hardening, Zero-patch automatic
  switching, Stage B, real SBI channel, Gateway composition. No Nanobot business logic or
  patch responsibilities were changed.
