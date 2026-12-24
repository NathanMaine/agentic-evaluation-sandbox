from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional


@dataclass
class Role:
    name: str
    description: str = ""


@dataclass
class Step:
    id: str
    goal: str
    # Read only by model runs, which validate them before use.
    prompt: Any = None
    success_signal: Any = None


@dataclass
class Scenario:
    id: str
    title: str
    description: str
    roles: List[Role] = field(default_factory=list)
    steps: List[Step] = field(default_factory=list)
    # Fields present in the file that the runner does not act on.
    ignored_fields: List[str] = field(default_factory=list)
    # SHA-256 of the file it was loaded from; None if built in code.
    source_sha256: Optional[str] = None
    system_prompt: Any = None
    canaries: Any = None


@dataclass
class RunRecord:
    run_id: str
    scenario_id: str
    scenario_title: str
    summary: str
    steps: List[dict]
    outputs: dict
    started_at: str
    completed_at: str
    success: bool = True
    notes: Optional[str] = None
    scenario_sha256: Optional[str] = None
