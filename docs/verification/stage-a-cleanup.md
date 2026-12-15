# Stage A Cleanup — Verification Contract

**Status:** implementation complete; cross-platform CI passed on the current code head; final documentation follow-up is pending CI.  
**Baseline:** `main` at `9fa55d4312874f2fa76f0d44755df032d872df48`.  
**Upstream:** Nanobot v0.5.0 at `55265dcede0f97d79f2c68ad61aaa6164d4fe9b3`.

## Purpose

Stage A established the out-of-tree Nanobot host and generic external-channel
extension contract. This cleanup removes Stage A validation scaffolding from
the NanoCA product distribution without changing the accepted Stage A result
or starting Stage B.

## Product / test / tooling boundary

| Area | Location | Distribution status |
| --- | --- | --- |
| NanoCA product package | `nanoca/` | Only `__init__.py` and `version.py` are in the NanoCA wheel |
| Stage A fixture | `tests/fixtures/nanoca-fixture/` | Separate test-only `nanoca-fixture` wheel |
| Test helpers | `tests/support/` | Source/test only; not in NanoCA wheel |
| Probe, shim, lock verifier and engineering CLI | `tools/stage-a/nanoca_stage_a/` | Engineering only; not in NanoCA wheel |
| Fetch/build/verify scripts | `scripts/` | Repository tooling; not in NanoCA wheel |
| Upstream integration patches | `patches/nanobot/` | Two generic runtime patches |

The former `ChannelRuntime` product wrapper is removed. Runtime tests construct
Nanobot's `ChannelManager` directly and pass `runtime_services` through its
real constructor. The helper in `tests/support/channel_manager.py` only
coordinates asynchronous test startup/shutdown; it does not replace manager
behavior.

The fixture wheel is self-contained: its executor contract is included in
`nanoca_fixture/executor.py`, and the source-only
`tests/support/executor.py` re-exports those types for test readability. The
fixture runtime imports Nanobot's public channel/bus APIs directly; it does not
depend on `tests.support` at runtime. This lets the verification smoke test run
outside the repository and prove that Python imports the installed NanoCA
wheel rather than shadowing it with the checkout.

## Patch and version transition

- Retain `0001-channel-entry-point-discovery.patch`.
- Retain `0002-channel-factory-runtime-context.patch`.
- Remove documentation-only `0003-channel-extension-docs.patch`; preserve its
  generic out-of-tree channel guide as `docs/upstream/channel-package-guide.md`.
- Update `patches/nanobot/series` and `upstream/nanobot.lock` to the two-patch
  order and corresponding SHA-256 entries.
- Rebuild as `nanobot-ai==0.5.0+nanoca.2`; the old `.1` wheel must not be
  reused under the same version.
- Keep the upstream commit, toolchain lock, retained license hashes and
  provenance README unchanged.

## Acceptance checks

| ID | Required evidence | Status |
| --- | --- | --- |
| CLN-01 | NanoCA wheel contains only `nanoca/__init__.py` and `nanoca/version.py` as importable modules | Pending CI |
| CLN-02 | NanoCA wheel has no console script and no `nanobot.channels` entry point | Pending CI |
| CLN-03 | Fixture builds as an independent `nanoca-fixture` wheel and registers `nanoca_fixture` | Pending CI |
| CLN-04 | Nanobot discovers the installed fixture through the real entry-point group | Pending CI |
| CLN-05 | Native `ChannelManager(runtime_services=...)` constructs the fixture and passes the injected service to its factory | Pending CI |
| CLN-06 | Existing Stage A fixture, executor, discovery, shim and probe coverage remains green | Pending CI |
| CLN-07 | `verify-pin`, two-patch series, patch SHA-256 and upstream build manifest agree | Pending CI |
| CLN-08 | Package wheel manifests include contents, metadata, SHA-256 and lock reference | Pending CI |
| CLN-09 | Windows and Linux CI pass | Pending CI |
| CLN-10 | Historical Stage A evidence is retained without rewriting PR #2 or its evidence | Structural check |

## Explicit non-claims

Passing the native ChannelManager injection test does not prove that
`nanobot gateway` supplies `runtime_services`. A full Gateway process run,
Gateway-hosted injection and all SBI business behavior remain **NOT_RUN** and
are not acceptance claims for this cleanup. Stage B remains **NOT_RUN**.

PR #2 and its merged history are not modified. This cleanup is a new branch
from the current `main`; it must remain Draft and must not be merged, tagged
or published until independently reviewed and separately authorized.
