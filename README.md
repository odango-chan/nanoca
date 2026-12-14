# NanoCA

NanoCA is a lightweight **Connection Agent** distribution built as a source-level
customization of [Nanobot](https://github.com/HKUDS/nanobot). It targets the
CAN-FD-NB-01 design (Draft / Proposed) and is currently at **Stage A: pinned
upstream baseline import**.

## Current status (2026-12-14)

- **Stage A / AT-NB-01 (upstream baseline import): implemented on branch
  `bootstrap/upstream-v0.5.0`, in a Draft PR pending independent review.** The
  pinned Nanobot v0.5.0 source tree and its complete Git history are merged into
  NanoCA's bootstrap history with a true merge commit.
- **No NanoCA business functionality exists yet.** There is no Python SBI
  Channel, no SKILL-first resolver, no CA runtime integration, no source
  trimming and no OpenAMSM / 5GC connectivity. `AT-NB-02` through `AT-NB-08`
  remain **NOT_RUN**.
- The old CA plugin IPC/manager and Go SBI plugin are **not** retired. The
  historical `ca-nanobot` out-of-tree Adapter route and its ADR-0001 are out of
  scope for this stage and are neither deprecated nor replaced by it.

## Pinned upstream baseline

| Field | Value |
| --- | --- |
| Upstream repository | <https://github.com/HKUDS/nanobot> |
| Version / tag | `v0.5.0` (tag verified to point at the commit below) |
| Commit | `55265dcede0f97d79f2c68ad61aaa6164d4fe9b3` |
| Import method | `git merge --no-ff --allow-unrelated-histories 55265dcede0f97d79f2c68ad61aaa6164d4fe9b3` |
| Import merge commit | `f626cb3ddf40dee9e3dfef03a528838cb1b6d8e0` |
| Lock record | [`upstream/nanobot.lock.json`](upstream/nanobot.lock.json) |
| Preserved upstream README | [`docs/upstream/nanobot-v0.5.0-README.md`](docs/upstream/nanobot-v0.5.0-README.md) |

The pinned commit is a real ancestor of this branch, not a copied snapshot:

```bash
git merge-base --is-ancestor 55265dcede0f97d79f2c68ad61aaa6164d4fe9b3 HEAD
git log -1 --format='%H%n%P' f626cb3ddf40dee9e3dfef03a528838cb1b6d8e0
```

The upstream `README.md` was moved to `docs/upstream/nanobot-v0.5.0-README.md`
verbatim (Git records the change as a pure rename) so this file can be the
NanoCA entry point without losing the original content or its provenance.

## Design basis

- [CAN-FD-NB-01 v0.4 — Nanobot baseline trimming and SBI Channel integration
  (Draft / Proposed)](https://docs.google.com/document/d/1cn25L2w_wsbmDF83XaYnY6_tfx7Dgy30T1bdbj6taWA/edit)
- Only Stage A is authorized in the current PR. The design document itself has
  not been accepted by this baseline import.

## Repository layout

| Path | Origin |
| --- | --- |
| `nanobot/`, `tests/`, `docs/`, `webui/`, `tui/`, `packages/`, `pyproject.toml`, `LICENSE`, `THIRD_PARTY_NOTICES.md`, `.github/` workflows, build entry points | Upstream Nanobot v0.5.0, unmodified (imported by merge commit `f626cb3`) |
| `README.md` (this file), `upstream/nanobot.lock.json`, `docs/upstream/nanobot-v0.5.0-README.md`, `tests/test_nanoca_upstream_baseline.py` | NanoCA-owned additions (separate commits after the import merge) |
| `.github/README.md` | NanoCA bootstrap note (updated to match the imported state) |

## Install and minimal verification

Requires Python >= 3.11 (upstream `pyproject.toml`).
[uv](https://docs.astral.sh/uv/) is recommended for the clean environment.

```bash
git clone https://github.com/odango-chan/nanoca.git
cd nanoca
git checkout bootstrap/upstream-v0.5.0

uv venv .venv --python 3.12
# Windows: uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
uv pip install --python .venv/bin/python -e ".[dev]"

# NanoCA baseline smoke test (pin record, license files, core imports, channel discovery)
# Windows: .venv\Scripts\python -m pytest ...
.venv/bin/python -m pytest tests/test_nanoca_upstream_baseline.py -q

# Reused upstream tests for the minimum core surface
.venv/bin/python -m pytest tests/channels/test_channel_plugins.py tests/tools/test_tool_registry.py tests/cli/test_entry.py -q

# Basic startup entry
.venv/bin/nanobot --version
```

This verifies installation, import of `AgentRunner` / `ToolRegistry` /
`AgentLoop` / `ChannelManager`, real channel descriptor discovery and the CLI
entry point. It does **not** prove a full agent conversation or network
connectivity; those require provider credentials and are out of scope for
Stage A.

> Windows note: the upstream CI installs optional channel dependencies before
> running the channel tests (`python -m scripts.install_channel_dependencies
> --all-channels`). Use the same step if a channel test needs its optional SDK.

## License and third-party notices

- `LICENSE` (MIT) and `THIRD_PARTY_NOTICES.md` are retained unmodified from
  upstream Nanobot v0.5.0.
- Copyright: "Copyright (c) 2025-present Xubin Ren and the nanobot
  contributors".

## References (external, read-only)

- [ca-openamsm-plugin](https://github.com/odango-chan/ca-openamsm-plugin): Go
  SBI protocol tests and fixtures.
- [ca-nanobot](https://github.com/odango-chan/ca-nanobot): historical
  integration and ADR.

Do not copy private CA repository contents, credentials or internal network
data into this public repository.
