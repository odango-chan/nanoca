# GitHub Actions evidence (Stage A verification)

Workflow: [`.github/workflows/stage-a-verify.yml`](../../../.github/workflows/stage-a-verify.yml)
(runs `scripts/verify.sh` on Ubuntu and `scripts/verify.ps1` on Windows; verification-only,
`permissions: contents: read`, no secrets, no publish/tag/release/merge).

## Run on the verified commit

- Run: [49487288200](https://github.com/odango-chan/nanoca/actions/runs/49487288200)
- Commit: `3e933a089395c777c88b230210a1a2d657ad211f` (verified code/toolchain commit; clean tree)
- Event: `pull_request`; Failed Jobs: **0**

| Platform | Job | Result | Time (UTC) | Job URL | Committed evidence |
| --- | --- | --- | --- | --- | --- |
| Ubuntu | Verify Ubuntu | **PASS** | 2026-12-15T07:21:48Z–07:22:19Z | [152345022110](https://github.com/odango-chan/nanoca/actions/runs/49487288200/job/152345022110) | [`ubuntu/`](ubuntu/) |
| Windows | Verify Windows | **PASS** | 2026-12-15T07:21:49Z–07:23:08Z | [152345021516](https://github.com/odango-chan/nanoca/actions/runs/49487288200/job/152345021516) | [`windows/`](windows/) |

Both CI jobs ran the same 22-step gate as local verification:

- 51 NanoCA tests passed, 0 skipped (Ubuntu 3.31 s; Windows 4.89 s)
- 108 upstream channel regression tests passed, 0 skipped (Ubuntu 5.27 s; Windows 7.86 s)
- `nanoca verify-pin`: 13/13 PASS
- `nanobot plugins list`: exit 0, lists `nanoca_fixture`
- probe: 11 PASS / 2 FAIL (known residuals, same as local)
- public-path scan: 134 tracked files, 0 findings
- wheel SHA-256: Windows `746a9c2f077dbac1d65067eeed2e3df411ad977381231bba8c561f035c159960`;
  Ubuntu `b529aedcc8238ecfc9040e84fcc89d7d6da9720178977d9aca8041e4b521b968`
- locked toolchain recorded in both build manifests: Python 3.12.13, uv 0.13.10,
  Hatchling 1.33.0 (plus pinned build environment). CI uses a Python 3.12 driver; the gate
  creates and verifies the exact 3.12.13 build/venv Python from the lock.

Evidence files are the downloaded `stage-a-evidence-Ubuntu` / `stage-a-evidence-Windows`
artifacts (sanitized by `scripts/verify.py`: paths appear as `$WORKSPACE`, `$BUILD_ROOT`,
`$EVIDENCE_ROOT`, `$HOME`, `$TEMP`). They include `verify-summary.json`, `verify-pin.json`,
`probe-final.json`, `build-manifest.json`, `logs/` and `build-logs/`.

## Iteration history

| Run | Commit | Ubuntu | Windows | Cause / fix |
| --- | --- | --- | --- | --- |
| [49485736065](https://github.com/odango-chan/nanoca/actions/runs/49485736065) | `211352664` | FAIL | FAIL | Ubuntu: evidence dir was inside the checkout, tripping verify-pin's import-boundary check. Windows: exact 3.12.13 was unavailable in GitHub's toolcache for Windows 2025. |
| [49486518531](https://github.com/odango-chan/nanoca/actions/runs/49486518531) | `83c8e548f` | PASS | FAIL | Windows: `Get-FileHash` unavailable in Windows PowerShell 5.1 spawned from a pwsh 7 parent; replaced with a .NET SHA-256 implementation in the build script. |
| [49487288200](https://github.com/odango-chan/nanoca/actions/runs/49487288200) | `3e933a089` | PASS | PASS | Verified commit; 0 failed jobs. |

The final docs/evidence commit re-runs the same workflow; its run is visible in the PR checks
for the final head and is reported with the final delivery summary.
