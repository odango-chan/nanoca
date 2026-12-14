# NanoCA

**Connection Agent built on Nanobot.**

**Status (2026-12-14): bootstrap documentation only.** The NanoCA repository does **not** yet contain an imported Nanobot source tree, a Python SBI Channel, CA Runtime integration or demonstrated system compatibility.

The proposed implementation is a small **source-level customization** of pinned [HKUDS/nanobot v0.5.0](https://github.com/HKUDS/nanobot/releases/tag/v0.5.0), commit `55265dcede0f97d79f2c68ad61aaa6164d4fe9b3`. It aims to reuse AgentRunner, ToolRegistry and native ChannelPlugin, while providing CA SKILL-first selection, a Python procedure runtime and an HTTP/2 SBI Channel.

## Design and scope

- **Single design source:** [CAN-FD-NB-01 v0.4 — Nanobot baseline trimming and SBI Channel integration (Draft)](https://docs.google.com/document/d/1cn25L2w_wsbmDF83XaYnY6_tfx7Dgy30T1bdbj6taWA/edit).
- **Planned first engineering step:** import the **exact pinned upstream history** on a separate Draft PR, preserve MIT and third-party notices, and verify installation and minimum smoke tests. No implementation PR is yet claimed.
- **Subsequent steps:** native Python SBI Channel, structured execution entry, SKILL / Python Runtime integration, evidence-based code and dependency trimming.
- **Reference only:** [ca-openamsm-plugin](https://github.com/odango-chan/ca-openamsm-plugin) (Go SBI protocol tests and fixtures) and [ca-nanobot](https://github.com/odango-chan/ca-nanobot) (historical integration and ADR).

The old CA plugin IPC/manager and Go SBI plugin must **not** be retired before the new workflow is actually accepted and verified. Do not copy private CA repository contents, credentials or internal network data into this public repository.

This is temporary bootstrap documentation; the original upstream README and complete Git provenance will be preserved during import. Engineering source, upstream lock, CI, tests and patch commits are **planned**, not present yet.
