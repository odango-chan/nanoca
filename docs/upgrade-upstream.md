# Upgrading the pinned Nanobot upstream

NanoCA never follows floating `main`. Every upstream change is an explicit,
reviewed pin change driven by `upstream/nanobot.lock`.

## 0. Preconditions

- You have write access to this repository and a clean branch from `main`.
- `git`, Python >= 3.11 and [`uv`](https://docs.astral.sh/uv/) are installed.
- You do not edit or depend on the `nanobot` source tree inside this repository;
  it does not exist. Upstream is materialized only into a temporary directory
  outside the repository.
- You do not add a `git submodule`, vendor upstream source, monkeypatch
  `nanobot`, fake the `nanobot.*` package path, or edit installed
  `site-packages`.

## 1. Choose and verify the new upstream revision

```bash
git ls-remote --tags https://github.com/HKUDS/nanobot.git vX.Y.Z
```

Confirm the tag resolves to the full commit SHA you intend to pin. Record the
SHA; never pin a branch or a short SHA. Check the upstream release notes and
whether the public extension gaps that required NanoCA's patches have been
closed natively.

## 2. Update `upstream/nanobot.lock`

Edit `upstream/nanobot.lock` (TOML):

- `[upstream]` `tag`, `commit`, `version` (`nanobot-ai` version), repository.
- `[build]` `local_version` — a **unique** PEP 440 local version, e.g.
  `0.5.1+nanoca.1` (increment the NanoCA build number when rebuilding).
- `[patches]` `order` and `[[patches.entries]]` (see step 4).
- Recompute `[license.sha256]` if upstream changed `LICENSE` or
  `THIRD_PARTY_NOTICES.md`.

If upstream changed the distribution name, update `[upstream].distribution` and
`pyproject.toml`'s exact requirement as well.

## 3. Materialize the pinned source outside the repository

```powershell
powershell -ExecutionPolicy Bypass -File scripts/fetch-upstream.ps1
```

```sh
sh scripts/fetch-upstream.sh
```

The script reads the lock, clones/fetches the exact commit into a temporary
directory outside the repository (under `%TEMP%` / `/tmp`, or
`NANOCA_BUILD_ROOT`), and verifies `git rev-parse HEAD` equals the lock commit.

## 4. Re-apply / rebase the minimal patch set

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build-upstream-wheel.ps1
```

```sh
sh scripts/build-upstream-wheel.sh
```

For each file in `patches/nanobot/series` (which must list the same files, in
the same order, as `[patches].order`), the build script runs
`git apply --check` and then `git apply` on a fresh copy of the pinned source.
A failure is a release blocker; do not silently drop or reorder a patch.

When a patch no longer applies, rebase it against the new pinned revision:

```bash
cd "$NANOCA_BUILD_ROOT/upstream-src/nanobot-vX.Y.Z"
git apply --reject path/to/0001-....patch
# resolve, then regenerate only the generic upstream extension point
# (no Connection Agent / SBI semantics in upstream code)
git diff > path/to/0001-....patch
```

Then update every `[[patches.entries]].sha256` in `upstream/nanobot.lock`.
Deleted files in the patch set are fine as long as `series` and `order` match.

Prefer retiring patches: if upstream now provides an equivalent generic
extension point (for example, native external channel entry-point discovery
and channel factory/runtime context), delete the corresponding patch and move
the integration mode toward zero-patch (see "Retiring patches" below).

## 5. Build the patched wheel with a unique local version

The build script:

1. starts from a fresh checkout of the pinned commit (outside the repository);
2. applies the patch series in order (`git apply --check` then `git apply`);
3. rewrites the temporary `pyproject.toml` version to the lock's
   `[build].local_version` (build metadata adaptation; never committed to
   upstream and never a source-mutating step in this repository);
4. builds the wheel with `NANOBOT_SKIP_WEBUI_BUILD=1`;
5. records patch SHA-256s, wheel SHA-256 and raw logs under the build root.

Verify the produced wheel filename and version match the lock. Do not commit
the wheel; record its SHA-256 in the verification record.

## 6. Update NanoCA's exact dependency

`pyproject.toml` must pin the exact patched distribution:

```toml
dependencies = ["nanobot-ai==<local_version>"]
```

An exact `==` requirement with the local version prevents accidental fallback
to the public `nanobot-ai` release. `nanoca verify-pin` fails when the installed
distribution version does not equal the lock's `local_version`.

## 7. Re-run the compatibility and verification gate

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
```

```sh
sh scripts/verify.sh
```

Then update and commit:

- `tests/` expectations if upstream changed public behavior;
- `docs/integration-path-analysis.md` and the probe baseline/post-patch
  evidence (`nanoca probe --json ...`);
- `docs/verification/stage-a.md` (or the current verification record) with
  executed commands, environment, exit codes, test counts, skips and SHA-256s;
- `README.md` pin table and integration-path summary.

Run the gate on Windows and Linux. Anything not executed is marked `NOT_RUN`.

## 8. Retiring patches / proving zero-patch

If the new upstream natively provides:

- discovery of out-of-tree channels (e.g. `nanobot.channels` entry points), and
- a generic way to construct an external channel with host-injected
  dependencies (factory/runtime context),

then:

1. Delete the corresponding patch files and remove them from `series` and
   `upstream/nanobot.lock`; set `[integration].mode` to `public-extension`
   (or `local-shim` if only a NanoCA-side shim remains).
2. Pin the public `nanobot-ai==X.Y.Z` (no local version, no patched wheel).
3. Run `scripts/build-upstream-wheel.*` only if a local build is still needed;
   otherwise install the exact public distribution.
4. Re-run `nanoca probe`, the fixture tests and the built-in channel regression.
   The probe must report external channel discovery and dependency injection
   as `PASS` on the public release.
5. Record the result in `docs/integration-path-analysis.md`.

Until then, the zero-patch route is **not** claimed: the probe baseline in
`docs/integration-path-analysis.md` records the upstream gaps that require the
current minimal patch set.

## 9. Prohibitions during an upgrade

- No merge of upstream history into NanoCA; no upstream source copy or
  submodule.
- No force-push, history rewrite, tag, release or repository visibility change.
- No Connection Agent specific semantics in upstream patches.
- No runtime modification of `site-packages`.
- No `main` branch tracking of a floating upstream HEAD.
