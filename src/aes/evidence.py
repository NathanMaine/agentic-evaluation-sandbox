from __future__ import annotations

import json
import re
from pathlib import Path

from .models import RunRecord

# The run id becomes a filename, so it must not be able to leave the runs directory.
_RUN_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


def validate_run_id(run_id: str) -> None:
    if not _RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError(
            f"invalid run id {run_id!r}: use 1-128 letters, digits, '.', '_' or '-', "
            "starting with a letter or digit"
        )


def ensure_out_dirs(out_dir: Path) -> tuple[Path, Path]:
    runs_dir = out_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir, runs_dir


def write_run_artifacts(run: RunRecord, out_dir: Path) -> tuple[Path, Path]:
    validate_run_id(run.run_id)
    out_dir, runs_dir = ensure_out_dirs(out_dir)
    run_path = runs_dir / f"{run.run_id}.json"
    try:
        run_file = run_path.open("x", encoding="utf-8")
    except FileExistsError:
        raise ValueError(
            f"run id {run.run_id!r} already exists at {run_path}; evidence is never overwritten"
        ) from None

    evidence_path = out_dir / "evidence.jsonl"
    try:
        with run_file:
            run_file.write(json.dumps(run.__dict__, indent=2))
        with evidence_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({
                "run_id": run.run_id,
                "scenario_id": run.scenario_id,
                "summary": run.summary,
                "success": run.success,
                "outputs": run.outputs,
            }) + "\n")
    except BaseException:
        # A record without its evidence line would block a retry with the same id.
        run_path.unlink(missing_ok=True)
        raise

    return run_path, evidence_path
