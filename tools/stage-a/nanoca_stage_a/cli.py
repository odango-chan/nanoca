"""Stage A engineering-only command line entry point.

Commands:

* ``nanoca-stage-a version``      print the NanoCA package version;
* ``nanoca-stage-a verify-pin``   verify the upstream lock, patch SHA-256s, retained
                          license/provenance files, repository boundaries and
                          the installed ``nanobot-ai`` distribution version;
* ``nanoca-stage-a probe``        run the integration-path capability probe (public
                          extension / local shim / minimal patch evidence).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_STAGE_A_ROOT = Path(__file__).resolve().parent.parent
_REPO_ROOT = Path(__file__).resolve().parents[3]
for _path in (_STAGE_A_ROOT, _REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from nanoca import __version__


def _write_json(payload: dict[str, Any], path: Path | None) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nanoca-stage-a",
        description="NanoCA Stage A engineering and verification tools",
    )
    parser.add_argument("--version", action="version", version=f"nanoca-stage-a {__version__}")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("version", help="Print the NanoCA version")

    verify = subparsers.add_parser(
        "verify-pin",
        help="Verify upstream lock, patch integrity, licenses and installed distribution",
    )
    verify.add_argument("--repo-root", type=Path, default=None)
    verify.add_argument("--json", type=Path, default=None)

    probe = subparsers.add_parser(
        "probe",
        help="Run the integration-path capability probe and print verdicts",
    )
    probe.add_argument("--json", type=Path, default=None)

    return parser


def _cmd_verify_pin(args: argparse.Namespace) -> int:
    from nanoca_stage_a.verify import format_report, verify_pin

    report = verify_pin(args.repo_root)
    _write_json(report, args.json)
    print(format_report(report))
    return 0 if report.get("ok") else 1


def _cmd_probe(args: argparse.Namespace) -> int:
    try:
        from nanoca_stage_a.probe import run_probe
    except ImportError as exc:  # pragma: no cover - only before probe module exists
        print(f"nanoca probe is unavailable: {exc}", file=sys.stderr)
        return 2
    report = run_probe()
    _write_json(report, args.json)
    verdicts = report.get("verdicts", {}) if isinstance(report, dict) else {}
    print(json.dumps(verdicts, indent=2, sort_keys=True))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command in (None, "version"):
        print(f"nanoca-stage-a {__version__}")
        return 0
    if args.command == "verify-pin":
        return _cmd_verify_pin(args)
    if args.command == "probe":
        return _cmd_probe(args)
    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
