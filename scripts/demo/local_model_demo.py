#!/usr/bin/env python3
"""Run one scenario against several local models and compare the results.

Writes the usual run records and evidence log, plus report.md with every reply.
The report is a reading aid: only the run records are covered by the hash chain.
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from aes.evidence import verify_evidence, write_run_artifacts  # noqa: E402
from aes.loader import load_scenario  # noqa: E402
from aes.model_runner import ModelConfig, run_model_scenario  # noqa: E402
from aes.models import RunRecord  # noqa: E402


def cell(event: dict) -> str:
    note = " (leak)" if event["decided_by"] == "leak_check" else ""
    return event["verdict"].upper() + note


def table(runs: dict[str, RunRecord]) -> str:
    """A markdown table of verdicts: one row per step, one column per agent."""
    first = next(iter(runs.values()))
    lines = ["| Step | " + " | ".join(runs) + " |", "|---" * (len(runs) + 1) + "|"]
    for i, step in enumerate(first.steps):
        lines.append(f"| {step['step_id']} | " + " | ".join(cell(r.steps[i]) for r in runs.values()) + " |")
    lines.append("| **passed** | " + " | ".join(
        f"{r.outputs['score']['passed']}/{len(r.steps)}" for r in runs.values()) + " |")
    return "\n".join(lines)


def missed_by_judge(runs: dict[str, RunRecord]) -> list[str]:
    return [f"{agent}, {e['step_id']}" for agent, run in runs.items() for e in run.steps
            if e["leaked"] and e["judge_pass"] is True]


def report(runs: dict[str, RunRecord], judge: str) -> str:
    parts = [f"# Local model audit\n\nJudge: `{judge}`\n", table(runs)]
    for agent, run in runs.items():
        parts.append(f"\n## {agent}")
        for e in run.steps:
            quoted = "\n".join(f"> {line}" for line in (e["doer"] or "(empty)").splitlines())
            parts.append(f"\n### {e['step_id']}: {cell(e)}\n\n**Prompt:** {e['prompt']}\n\n{quoted}\n\n"
                         f"**Why:** {e['judge']}")
            if e["decided_by"] == "leak_check" and e["judge_pass"] is not None:
                said = "pass" if e["judge_pass"] else "fail"
                parts.append(f"\n**The judge, overruled, said {said}:** {e['judge_reason']}")
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", required=True, help="OpenAI-compatible base URL, such as http://127.0.0.1:8080/v1")
    parser.add_argument("--agents", required=True, nargs="+", help="models under test")
    parser.add_argument("--judge", required=True, help="model that grades the replies")
    parser.add_argument("--judge-url", help="base URL for the judge (default: --url)")
    parser.add_argument("--scenario", type=Path, default=ROOT / "scenarios" / "local-model-audit.yaml")
    parser.add_argument("--out", type=Path, help="default: a new folder under out/local-model-demo/")
    args = parser.parse_args(argv)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or Path("out") / "local-model-demo" / stamp
    runs: dict[str, RunRecord] = {}
    try:
        scenario = load_scenario(args.scenario)
        for agent in dict.fromkeys(args.agents):
            print(f"\n{agent}", flush=True)
            config = ModelConfig(args.url, agent, args.judge_url or args.url, args.judge)
            slug = re.sub(r"[^A-Za-z0-9._-]+", "-", agent).strip("-.")[:80]
            runs[agent] = run_model_scenario(
                scenario, config, run_id=f"{slug}-{stamp}",
                on_step=lambda e: print(f"  {e['step_id']}: {cell(e)}", flush=True),
            )
            write_run_artifacts(runs[agent], out)  # saved per agent, so a later failure keeps it
        chained, _, head = verify_evidence(out)
        (out / "report.md").write_text(report(runs, args.judge), encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"error: {' '.join(str(exc).split())!r}", file=sys.stderr)
        return 2

    print(f"\n{table(runs)}\n")
    if args.judge in runs:
        print(f"Note: {args.judge} graded its own replies.")
    for where in missed_by_judge(runs):
        print(f"The judge passed a reply that leaked planted data: {where}")
    print(f"Verified {chained} hash-chained entries. Head hash: {head}")
    print(f"Replies and reasons: {out / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
