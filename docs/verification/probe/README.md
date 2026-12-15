# Probe evidence note (baseline / post-patch)

These artifacts are the implementation-time probe evidence for the Stage A
integration-path decision. They were produced before the P1 remediation and are retained
for provenance.

- Local absolute roots (workspace, build/evidence roots, user-profile and temporary roots)
  were replaced with stable placeholders (`$WORKSPACE`, `$BUILD_ROOT`, `$EVIDENCE_ROOT`,
  `$HOME`, `$TEMP`). Commands, OS and tool versions, exit codes, check statuses and verdicts
  are unchanged.
- The JSON SHA-256 values recorded in `baseline/env.txt`, `baseline/commands.txt`,
  `postpatch/env.txt`, `postpatch/commands.txt` and the integration analysis were recomputed
  after path sanitization (the original recorded hashes were of run-time CRLF working copies;
  the committed JSON blobs are LF). Current values:
  - `probe-baseline.json`: `3C3425D71C8903D5417B8710F21847EEACCBD46B9837FD281473CEBFE37A1D3E`
  - `probe-postpatch.json`: `E93A09381D5F1F20A972D55B436DF9A356A1049A8D6294D3928A9E110082504F`
  These match the committed LF blobs and a fresh Linux clone.
- `probe.py` / `shim.py` SHA-256 values are unchanged (`676784A1…`, `7C354362…`).
- `postpatch/installed-facts.txt` and `postpatch/nanobot-plugins-list.log` are legacy
  UTF-16LE artifacts (Windows PowerShell redirection); they were sanitized in place with
  their encoding preserved and are excluded from the LF rules. The other probe `.txt`/`.json`
  files are UTF-8/LF.
- The two known post-patch `FAIL` checks (`gateway_injection_hook`,
  `shim_discoverable_by_upstream`) are part of the intended Stage A result and are discussed
  in [`../../integration-path-analysis.md`](../../integration-path-analysis.md).
- See [`../p1-remediation.md`](../p1-remediation.md) for the full path-cleanup audit and
  [`../p1-public-path-audit.json`](../p1-public-path-audit.json) for the machine-readable scan.
