# Stage A Cleanup — Verification Report

**Status:** Implementation and Windows/Linux CI PASS; read-only second-pass review found no blocking code issue; independent third-party review remains PENDING.  
**PR:** [#3 — refactor(nanoca): isolate Stage A tooling and fixture from product wheel](https://github.com/odango-chan/nanoca/pull/3) (**OPEN / Draft; not merged**).  
**Verified implementation head:** `ad7b8cb8ad93ebee828d4d786d48a8d232fe03ff` (CI run #11; this report refresh is documentation-only).  
**Baseline:** `main` at `9fa55d4312874f2fa76f0d44755df032d872df48`.  
**Upstream:** Nanobot v0.5.0 at `55265dcede0f97d79f2c68ad61aaa6164d4fe9b3`.

## 1. Purpose and boundaries

Stage A established the out-of-tree Nanobot host and generic external-channel
extension contract. This cleanup separates that verification scaffolding from
the NanoCA product distribution. It does not rewrite or revert merged PR #2
and does not start Stage B.

The former `ChannelRuntime` wrapper is removed. Tests construct Nanobot's
native `ChannelManager` directly and exercise the real
`ChannelManager(runtime_services=...)` injection path. The helper in
`tests/support/channel_manager.py` only coordinates asynchronous test
startup/shutdown; it does not replace manager behavior.

The fixture wheel is self-contained. Its executor contract lives in
`nanoca_fixture/executor.py`; `tests/support/executor.py` re-exports those
types for test readability. The fixture runtime imports Nanobot channel/bus
APIs directly and does not depend on `tests.support` at runtime.

The documentation-only Patch 0003 was removed from the upstream patch series.
Its generic out-of-tree channel guidance is preserved in
`docs/upstream/channel-package-guide.md`.

## 2. Package and upstream manifest evidence

CI run #11: [workflow run 49542165280](https://github.com/odango-chan/nanoca/actions/runs/49542165280).

| Item | Ubuntu | Windows |
| --- | --- | --- |
| NanoCA tests | 50 passed | 50 passed |
| Upstream channel regression tests | 108 passed | 108 passed |
| Public-path scan | 218 files, 0 findings | 218 files, 0 findings |
| Locked build Python | 3.12.13 | 3.12.13 |
| uv | 0.13.10 | 0.13.10 |
| Hatchling | 1.33.0 | 1.33.0 |
| verify-pin / Stage A probe | PASS / PASS | PASS / PASS |
| Installed-wheel smoke / `uv pip check` | PASS / PASS | PASS / PASS |

### Lock and retained patches

- `upstream/nanobot.lock` SHA-256:
  `2d6c35635ff10b080129f1dca2cb2ee81cac826520012da1cb261596a8fd50ea`
- Patched upstream version: `nanobot-ai==0.5.0+nanoca.2`
- Patch 0001 SHA-256:
  `91f2ad33038bbdbb849d094ba5c6bc751ba100169030651a2ec5d0dde75644e3`
- Patch 0002 SHA-256:
  `e795dcbd1cf07e3c3b74cdc51df895d5d899a47845bace14fa674ee0cf8c4378`
- Patch 0003 is absent from `patches/nanobot/series` and the lock.

### Wheel manifest

The CI artifact `package-build-manifest.json` records complete archive member
lists, package metadata, dependency pins and SHA-256 values. The main NanoCA
wheel contains only two importable modules and has no entry-point metadata.
The separate fixture wheel owns the only `nanobot.channels` entry point.

| Distribution | Ubuntu SHA-256 | Windows SHA-256 | Importable modules / entry points |
| --- | --- | --- | --- |
| `nanobot-ai==0.5.0+nanoca.2` | `8fb8664628f91f4f3e804be91622dc4ff8a7422827737c180e33d419154e5b80` | `173c562d28b777757fbc0dfefb397df839dfb0149a37edef79cd351ee7644362` | Patched upstream wheel; version and lock match |
| `nanoca==0.1.0` | `3c9700847c41ea8ef1fa263ddd62d3c8c85a908e99827cab6331b66108838a5a` | `d162555bd8e086a0e3e972be33e38717b074ab49c083e28a44956fb7338a7f29` | `nanoca/__init__.py`, `nanoca/version.py`; no entry points |
| `nanoca-fixture==0.1.0` | `503988f4cec1218a53505af7f192d534d92f8a529263229e11e318f46e616dbf` | `c95324321c614a177b4439db74dc77e5fe567678dfd4058b5f8f4aade2f31101` | Six `nanoca_fixture/*.py` modules; `nanobot.channels:nanoca_fixture` |

The NanoCA wheel also carries its license and third-party notices under
`.dist-info/licenses/`; these are distribution metadata, not extra product
modules. Windows and Ubuntu wheel archive hashes are recorded separately;
this report makes no bit-for-bit cross-platform reproducibility claim. Their
package names, versions, dependency pins, importable module lists and entry
point boundaries match.

## 3. Acceptance matrix

| ID | Required evidence | Result |
| --- | --- | --- |
| CLN-01 | NanoCA wheel contains only `nanoca/__init__.py` and `nanoca/version.py` as importable modules | PASS |
| CLN-02 | NanoCA wheel has no console script and no `nanobot.channels` entry point | PASS |
| CLN-03 | Fixture builds as an independent `nanoca-fixture` wheel and registers `nanoca_fixture` | PASS |
| CLN-04 | Nanobot discovers the installed fixture through the real entry-point group | PASS |
| CLN-05 | Native `ChannelManager(runtime_services=...)` constructs the fixture and passes the injected service to its factory | PASS |
| CLN-06 | Stage A fixture, executor, discovery, shim and probe coverage remains green | PASS — 50 tests |
| CLN-07 | `verify-pin`, two-patch series, patch SHA-256 and upstream build manifest agree | PASS |
| CLN-08 | Package wheel manifests include file lists, metadata, SHA-256 and lock reference | PASS |
| CLN-09 | Windows and Ubuntu CI pass | PASS |
| CLN-10 | Historical Stage A evidence is retained; PR #2 is unchanged | PASS |

## 4. Second-pass review and independent-review status

A fresh second-pass review checked the current PR diff against CLN-01–CLN-10,
the installed-wheel manifests, native ChannelManager factory injection,
the two-patch lock/series/hash chain, and the Windows/Linux evidence. No
blocking implementation or architecture-boundary issue was found.

This second pass was performed by the implementation assistant; it is **not**
a separate independent reviewer. An earlier PR issue comment was titled
"Independent review — PASS", but it was authored by the PR owner and therefore
does not qualify as an independent review. That comment has been corrected to
identify itself as an implementation-side self-review. No separate independent
GitHub review has been submitted. The PR therefore remains Draft and must not
be treated as finally accepted until a separate reviewer completes the review.

The review also caught two small hygiene issues: a stale test docstring still
mentioned the removed `ChannelRuntime` wrapper, and the synchronous-executor
negative test no longer asserted that the inbound bus remained empty. Both
were corrected in commit `b17167e`; CI run #10 re-ran the full cross-platform
gate successfully.

The latest follow-up run #11 then re-ran the complete gate on implementation
head `ad7b8cb`. It passed on Windows and Ubuntu with 50 NanoCA tests, 108
upstream channel regression tests, 218 tracked files scanned with no findings,
and refreshed product/fixture/upstream wheel manifests. The hash table above
records the run #11 artifacts.

## 5. Explicit non-claims

Passing the native ChannelManager injection test does not prove that
`nanobot gateway` supplies `runtime_services`. Full Gateway process execution,
Gateway-hosted injection, production SBI traffic, CA Procedure Runtime, CA Tool
integration and Owner invocation remain **NOT_RUN**. Stage B remains
**NOT_RUN**.

PR #3 is OPEN / Draft. It has not been merged, tagged or published. PR #2 and
its historical verification evidence remain unchanged.
