# NanoCA bootstrap note

This file is kept from the NanoCA repository bootstrap. The project entry point
is the root [`README.md`](../README.md); the pinned upstream record is
[`upstream/nanobot.lock.json`](../upstream/nanobot.lock.json); the preserved
original Nanobot README is
[`docs/upstream/nanobot-v0.5.0-README.md`](../docs/upstream/nanobot-v0.5.0-README.md).

## Current state (Stage A, 2026-12-14)

- The pinned Nanobot v0.5.0 source tree and full Git history are imported on
  branch `bootstrap/upstream-v0.5.0` (Draft PR, pending independent review):
  tag `v0.5.0` -> commit `55265dcede0f97d79f2c68ad61aaa6164d4fe9b3`.
- NanoCA-specific functionality is **not implemented**: no Python SBI Channel,
  no SKILL-first resolver, no CA runtime integration, no source trimming and no
  OpenAMSM / 5GC connectivity. `AT-NB-02` through `AT-NB-08` are NOT_RUN.
- Upstream source is unmodified by this bootstrap; the upstream README was
  moved verbatim to `docs/upstream/nanobot-v0.5.0-README.md`, and NanoCA-owned
  files are added in separate commits.

## Design and scope

- Single design source: [CAN-FD-NB-01 v0.4 — Nanobot baseline trimming and SBI
  Channel integration (Draft /
  Proposed)](https://docs.google.com/document/d/1cn25L2w_wsbmDF83XaYnY6_tfx7Dgy30T1bdbj6taWA/edit).
- Stage A only: import the pinned upstream history, preserve MIT and
  third-party notices, and verify installation plus minimum smoke tests.
- Later stages (not yet started): Python SBI Channel, structured execution
  entry, SKILL / Python runtime integration, evidence-based code and dependency
  trimming.
- Reference only: [ca-openamsm-plugin](https://github.com/odango-chan/ca-openamsm-plugin)
  (Go SBI protocol tests and fixtures) and
  [ca-nanobot](https://github.com/odango-chan/ca-nanobot) (historical
  integration and ADR).

NanoCA is a new source-level customization distribution, distinct from the
historical `ca-nanobot` out-of-tree Adapter route. The old repository's
ADR-0001 is out of scope for this stage and is not deprecated or replaced by
it. The old CA plugin IPC/manager and Go SBI plugin must **not** be retired
before the new workflow is actually accepted and verified.

Do not copy private CA repository contents, credentials or internal network
data into this public repository.
