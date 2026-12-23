from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .evidence import verify_evidence, write_run_artifacts
from .loader import load_scenario
from .runner import simulate_run


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="aes", description="Agentic Evaluation Sandbox CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run a scenario with stubbed Doer/Judge")
    run_parser.add_argument("--scenario", required=True, type=Path, help="Path to scenario YAML/JSON file")
    run_parser.add_argument("--out", default=Path("out"), type=Path, help="Output directory (default: out)")
    run_parser.add_argument("--run-id", default=None, help="Optional run identifier")

    verify_parser = subparsers.add_parser("verify", help="Check the evidence log and run records for tampering")
    verify_parser.add_argument("--out", default=Path("out"), type=Path, help="Output directory (default: out)")
    verify_parser.add_argument("--expect-head", default=None, help="Head hash saved earlier; must still be in the chain")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "run":
        try:
            scenario = load_scenario(args.scenario)
            run_record = simulate_run(scenario, run_id=args.run_id)
            run_path, evidence_path = write_run_artifacts(run_record, args.out)
        except (OSError, ValueError) as exc:
            # Expected operator errors get one readable line; real bugs still raise.
            print(f"aes: error: {' '.join(str(exc).split())}", file=sys.stderr)
            return 2
        print(f"Run saved to {run_path}")
        print(f"Evidence appended to {evidence_path}")
        warning = "aes: warning: stub run, no agent was evaluated; success=true only means the run completed."
        if scenario.ignored_fields:
            # Field names come from the file, so escape anything that could forge terminal output.
            names = (name if name.isprintable() else repr(name) for name in scenario.ignored_fields)
            warning += f" Ignored scenario fields: {', '.join(names)}"
        print(warning, file=sys.stderr)
        return 0

    if args.command == "verify":
        try:
            chained, unhashed, head = verify_evidence(args.out, args.expect_head)
        except ValueError as exc:
            print(f"aes: verify failed: {' '.join(str(exc).split())}", file=sys.stderr)
            return 1
        except OSError as exc:
            print(f"aes: error: {' '.join(str(exc).split())}", file=sys.stderr)
            return 2
        print(f"Verified {chained} hash-chained {'entry' if chained == 1 else 'entries'}")
        print(f"Head hash: {head}")
        if unhashed:
            print(
                f"Note: {unhashed} earlier {'entry' if unhashed == 1 else 'entries'} predate hashing "
                "and their run records are not checked; the log lines are anchored from the first hashed entry"
            )
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
