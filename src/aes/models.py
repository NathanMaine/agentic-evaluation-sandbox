from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class Role:
    name: str
    description: str = ""


@dataclass
class Step:
    id: str
    goal: str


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
