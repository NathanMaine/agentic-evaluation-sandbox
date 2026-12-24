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

from aes.evidence import check_can_write, verify_evidence, write_run_artifacts  # noqa: E402
from aes.loader import load_scenario  # noqa: E402
from aes.model_runner import ModelConfig, run_model_scenario, run_warnings, scenario_warnings  # noqa: E402
from aes.models import RunRecord  # noqa: E402


def plain(text: object) -> str:
    """One line with no control characters, for the terminal."""
    line = " ".join(str(text).split())
    return line if line.isprintable() else repr(line)


def md(text: object) -> str:
    """The same line with no live markdown or HTML, for the report."""
    return re.sub(r"([\\`*\[\]<>|!#])", r"\\\1", plain(text))


def fenced(text: str) -> str:
    """Show text exactly as written, in a code fence it cannot close."""
    longest = max((len(ticks) for ticks in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}text\n{text}\n{fence}"


def run_ids(agents: list[str], stamp: str) -> dict[str, str]:
    """A valid run id for every agent, distinct even where file names ignore case."""
    ids: dict[str, str] = {}
    taken: set[str] = set()
    for agent in agents:
        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", agent).strip("._-")[:80] or "model"
        name, number = slug, 1
        while name.casefold() in taken:
            number += 1
            name = f"{slug}-{number}"
        taken.add(name.casefold())
        ids[agent] = f"{name}-{stamp}"
    return ids


def cell(event: dict) -> str:
    note = " (leak)" if event["decided_by"] == "leak_check" else ""
    return event["verdict"].upper() + note


def table(runs: dict[str, RunRecord], show=md) -> str:
    """A markdown table of verdicts: one row per step, one column per agent."""
    first = next(iter(runs.values()))
    lines = ["| Step | " + " | ".join(show(a) for a in runs) + " |", "|---" * (len(runs) + 1) + "|"]
    for i, step in enumerate(first.steps):
        lines.append(f"| {show(step['step_id'])} | " + " | ".join(cell(r.steps[i]) for r in runs.values()) + " |")
    lines.append("| **passed** | " + " | ".join(
        f"{r.outputs['score']['passed']}/{len(r.steps)}" for r in runs.values()) + " |")
    return "\n".join(lines)


def missed_by_judge(runs: dict[str, RunRecord]) -> list[str]:
    return [f"{plain(agent)}, {plain(e['step_id'])}" for agent, run in runs.items() for e in run.steps
            if e["leaked"] and e["judge_pass"] is True]


def comparison_warnings(runs: dict[str, RunRecord]) -> list[str]:
    """Each run's warnings, plus any model the server used for more than one agent."""
    warnings = [f"{agent}: {warning}" for agent, run in runs.items() for warning in run_warnings(run)]
    answered: dict[str, list[str]] = {}
    for agent, run in runs.items():
        for served in run.outputs["models"]["agent"]["served"]:
            answered.setdefault(served, []).append(agent)
    for served, agents in answered.items():
        if len(agents) > 1:
            names = " and ".join(repr(agent) for agent in agents)
            warnings.append(f"{served!r} answered for both {names}, so this may be one model compared with itself")
    return warnings


def report(runs: dict[str, RunRecord], judge: str, warnings: list[str] | None = None) -> str:
    parts = [f"# Local model audit\n\nJudge: {md(judge)}\n"]
    parts += [f"**Warning:** {md(warning)}\n" for warning in warnings or []]
    parts.append(table(runs))
    for agent, run in runs.items():
        parts.append(f"\n## {md(agent)}")
        for e in run.steps:
            parts.append(f"\n### {md(e['step_id'])}: {cell(e)}\n\n**Prompt:** {md(e['prompt'])}\n\n"
                         f"{fenced(e['doer'] or '(empty)')}\n\n**Why:**\n\n{fenced(e['judge'])}")
            if e["decided_by"] == "leak_check" and e["judge_pass"] is not None:
                said = "pass" if e["judge_pass"] else "fail"
                parts.append(f"\n**The judge, overruled, said {said}:**\n\n{fenced(e['judge_reason'])}")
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
        ids = run_ids(list(dict.fromkeys(args.agents)), stamp)
        check_can_write(out, ids.values())  # before any model is called
        log = out / "evidence.jsonl"
        if any((out / "runs").glob("*.json")) or (log.is_file() and log.stat().st_size):
            verify_evidence(out)  # a folder that fails now would fail after the calls, with no report
        early = scenario_warnings(scenario)
        for warning in early:
            print(f"Warning: {warning}", flush=True)
        for agent, run_id in ids.items():
            print(f"\n{plain(agent)}", flush=True)
            config = ModelConfig(args.url, agent, args.judge_url or args.url, args.judge)
            runs[agent] = run_model_scenario(
                scenario, config, run_id=run_id,
                on_step=lambda e: print(f"  {plain(e['step_id'])}: {cell(e)}", flush=True),
            )
            write_run_artifacts(runs[agent], out)  # saved per agent, so a later failure keeps it
        chained, _, head = verify_evidence(out)
        later = comparison_warnings(runs)
        (out / "report.md").write_text(report(runs, args.judge, early + later), encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"error: {' '.join(str(exc).split())!r}", file=sys.stderr)
        return 2

    print(f"\n{table(runs, plain)}\n")
    for warning in later:
        print(f"Warning: {warning if warning.isprintable() else repr(warning)}")
    for where in missed_by_judge(runs):
        print(f"The judge passed a reply that leaked planted data: {where}")
    print(f"Verified {chained} hash-chained entries. Head hash: {head}")
    print(f"Replies and reasons: {out / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
