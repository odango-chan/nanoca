# Patch-builder supplementary evidence note

These artifacts are supplementary upstream evidence captured during Stage A implementation
(fresh patched checkout, all channel SDKs installed): full `tests/channels` 233 passed,
targeted 53 passed, `ruff` clean, negative guard failures, and clean-venv generic
entry-point smoke. They are retained as historical evidence and were not re-run during the
P1 remediation.

- Local absolute roots in these logs/manifests were replaced with stable placeholders
  (`$WORKSPACE`, `$BUILD_ROOT`, `$EVIDENCE_ROOT`, `$HOME`, `$TEMP`).
- The legacy PowerShell-redirected logs (three `guard-*.err` and five pytest/smoke `.log`
  files) are UTF-16LE; they were sanitized in place with their encoding preserved. They still
  decode and retain the original commands, exit codes and test counts. They are not covered
  by the LF pins for the newer evidence directories.
- Patch SHA-256 values and the historical wheel SHA-256 values (`746a9c2f…` Windows,
  `37f68c86…` Linux patch-builder build) are unchanged. The wheels are not committed.
- See [`../p1-remediation.md`](../p1-remediation.md) for the audit and the evidence-integrity
  checks.
