from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .evidence import check_can_write, verify_evidence, write_run_artifacts
from .loader import load_scenario
from .model_runner import ModelConfig, run_model_scenario, run_warnings, scenario_warnings
from .runner import simulate_run


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="aes", description="Agentic Evaluation Sandbox CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run a scenario (stub unless a model is given)")
    run_parser.add_argument("--scenario", required=True, type=Path, help="Path to scenario YAML/JSON file")
    run_parser.add_argument("--out", default=Path("out"), type=Path, help="Output directory (default: out)")
    run_parser.add_argument("--run-id", default=None, help="Optional run identifier")
    model = run_parser.add_argument_group("model run (OpenAI-compatible endpoint; without these, the stub runs)")
    model.add_argument("--agent-url", help="Base URL, such as http://127.0.0.1:8080/v1")
    model.add_argument("--agent-model", help="Model under test")
    model.add_argument("--judge-url", help="Base URL for the judge (default: --agent-url)")
    model.add_argument("--judge-model", help="Model that grades the replies")
    model.add_argument("--max-tokens", type=int, default=2000, help="Limit per reply (default: 2000)")
    model.add_argument("--timeout", type=float, default=300.0, help="Seconds to wait per reply (default: 300)")

    verify_parser = subparsers.add_parser("verify", help="Check the evidence log and run records for tampering")
    verify_parser.add_argument("--out", default=Path("out"), type=Path, help="Output directory (default: out)")
    verify_parser.add_argument("--expect-head", default=None, help="Head hash saved earlier; must still be in the chain")
    return parser


def _printable(text: str) -> str:
    """Escape text from a file or a model that could forge terminal output."""
    return text if text.isprintable() else repr(text)


def _model_config(args: argparse.Namespace) -> ModelConfig | None:
    if all(value is None for value in (args.agent_url, args.agent_model, args.judge_url, args.judge_model)):
        return None
    # A present but empty option (an unset shell variable) is a mistake, not a request for the stub.
    if not (args.agent_url and args.agent_model and args.judge_model) or args.judge_url == "":
        raise ValueError("a model run needs --agent-url, --agent-model and --judge-model, none of them empty")
    return ModelConfig(
        agent_url=args.agent_url,
        agent_model=args.agent_model,
        judge_url=args.judge_url or args.agent_url,
        judge_model=args.judge_model,
        max_tokens=args.max_tokens,
        timeout=args.timeout,
    )


def _print_step(event: dict) -> None:
    how = f" ({event['decided_by'].replace('_', ' ')})" if event["decided_by"] else ""
    print(f"  {_printable(event['step_id'])}: {event['verdict'].upper()}{how}", file=sys.stderr, flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "run":
        try:
            config = _model_config(args)
            scenario = load_scenario(args.scenario)
            if config is None:
                run_record = simulate_run(scenario, run_id=args.run_id)
            else:
                # Fail before minutes of model calls, not after them.
                check_can_write(args.out, [] if args.run_id is None else [args.run_id])
                for warning in scenario_warnings(scenario):
                    print(f"aes: warning: {_printable(warning)}", file=sys.stderr)
                run_record = run_model_scenario(scenario, config, run_id=args.run_id, on_step=_print_step)
            run_path, evidence_path = write_run_artifacts(run_record, args.out)
        except (OSError, ValueError) as exc:
            # Expected operator errors get one readable line; real bugs still raise.
            print(f"aes: error: {_printable(' '.join(str(exc).split()))}", file=sys.stderr)
            return 2
        print(f"Run saved to {run_path}")
        print(f"Evidence appended to {evidence_path}")
        if config is not None:
            print(f"Result: {run_record.outputs['score']['reason']}")
            for warning in run_warnings(run_record):
                print(f"aes: warning: {_printable(warning)}", file=sys.stderr)
            return 0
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
