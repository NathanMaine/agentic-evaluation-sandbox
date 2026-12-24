from __future__ import annotations

import uuid
from datetime import datetime, timezone

from .models import RunRecord, Scenario


def simulate_run(scenario: Scenario, run_id: str | None = None) -> RunRecord:
    started_at = datetime.now(timezone.utc)
    generated_run_id = run_id if run_id is not None else str(uuid.uuid4())

    events = []
    for step in scenario.steps:
        doer_action = f"doer: completed goal '{step.goal}'"
        judge_action = f"judge: approved '{step.id}'"
        events.append({
            "step_id": step.id,
            "goal": step.goal,
            "doer": doer_action,
            "judge": judge_action,
            "evaluated": False,
        })

    summary = f"Executed {len(events)} steps with stubbed Doer/Judge"
    outputs = {
        "score": {
            "success": True,
            "reason": "deterministic stub",
            "evaluated": False,
        },
        "ignored_fields": list(scenario.ignored_fields),
    }

    completed_at = datetime.now(timezone.utc)
    return RunRecord(
        run_id=generated_run_id,
        scenario_id=scenario.id,
        scenario_title=scenario.title,
        summary=summary,
        steps=events,
        outputs=outputs,
        started_at=started_at.isoformat(),
        completed_at=completed_at.isoformat(),
        success=True,
        scenario_sha256=scenario.source_sha256,
        notes=(
            "Stub run: no agent was executed and nothing was evaluated. "
            "success=true means the run completed, not that any behavior passed."
        ),
    )
