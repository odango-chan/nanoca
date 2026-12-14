# NanoCA

**Connection Agent built on Nanobot.**

> **Bootstrap only — no Nanobot source has been imported and no SBI Channel has been implemented or verified.**

NanoCA targets a small Python-native Connection Agent distribution built from a **pinned upstream Nanobot release** plus reviewable CA changes. It intends to reuse Nanobot's AgentRunner, tool and channel mechanisms while retaining CA's SKILL-first selection, deterministic Python procedure execution, and verifiable Owner outcomes.

## Source and implementation status

- Upstream baseline: [HKUDS/nanobot v0.5.0](https://github.com/HKUDS/nanobot/releases/tag/v0.5.0), commit `55265dcede0f97d79f2c68ad61aaa6164d4fe9b3`.
- Current repository: **bootstrap metadata only**, not a forked source tree yet.
- Target feature: Python SBI Channel for OpenAMSM (HTTP/2 h2c, JSON/multipart, Content-ID, raw N1/N2, correlated HTTP response).
- Design authority: [CAN-FD-NB-01 v0.2 (Draft)](https://docs.google.com/document/d/1cn25L2w_wsbmDF83XaYnY6_tfx7Dgy30T1bdbj6taWA/edit).
- Historical adapter: [ca-nanobot](https://github.com/odango-chan/ca-nanobot); historical Go protocol reference: [ca-openamsm-plugin](https://github.com/odango-chan/ca-openamsm-plugin).

Read [docs/nanoca/IMPLEMENTATION.md](../docs/nanoca/IMPLEMENTATION.md) and [docs/nanoca/DSH_HANDOFF.md](../docs/nanoca/DSH_HANDOFF.md) before implementation. The Python import helper is **opt-in**: it checks the exact upstream release SHA and imports upstream history into a feature branch only with `--apply`. It refuses to merge directly on `main`.

**No compatibility or business E2E PASS is claimed.** The existing standalone h2c probe is transport-only, not a NanoCA integration test.
