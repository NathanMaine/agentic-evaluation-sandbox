from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from .models import Role, Scenario, Step

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover - optional dependency
    yaml = None


def _read_structured_file(path: Path) -> Dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".yaml", ".yml"} and yaml is not None:
        try:
            return yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise ValueError(f"not valid YAML: {exc}") from exc
    # Fallback to JSON for both .json and simple YAML-as-JSON cases
    return json.loads(text)


# "version" and "author" are descriptive metadata, so they are not reported as ignored.
_SCENARIO_KEYS = {"id", "title", "description", "roles", "steps", "version", "author"}
_ROLE_KEYS = {"name", "description"}
_STEP_KEYS = {"id", "goal"}


def _ignored_fields(data: Dict[str, Any]) -> List[str]:
    ignored = {str(k) for k in data if k not in _SCENARIO_KEYS}
    for key, known in (("roles", _ROLE_KEYS), ("steps", _STEP_KEYS)):
        ignored |= {f"{key}[].{k}" for item in _mappings(data, key) for k in item if k not in known}
    return sorted(ignored)


def _text(data: Dict[str, Any], key: str, default: str, where: str = "") -> str:
    value = data.get(key)
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        raise ValueError(f"'{where}{key}' must be a single value, not a mapping or list")
    return str(value)


def _mappings(data: Dict[str, Any], key: str) -> List[Dict[str, Any]]:
    items = data.get(key)
    if items is None:
        return []
    if not isinstance(items, list):
        raise ValueError(f"'{key}' must be a list")
    for i, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"{key}[{i}] must be a mapping")
    return items


def load_scenario(path: Path) -> Scenario:
    data = _read_structured_file(path)
    if not isinstance(data, dict):
        raise ValueError("Scenario file must contain a JSON/YAML object")

    roles = [
        Role(
            name=_text(r, "name", "Role", f"roles[{i}]."),
            description=_text(r, "description", "", f"roles[{i}]."),
        )
        for i, r in enumerate(_mappings(data, "roles"), start=1)
    ]

    steps: List[Step] = []
    seen_ids: set[str] = set()
    for i, raw in enumerate(_mappings(data, "steps"), start=1):
        goal = raw.get("goal")
        if not isinstance(goal, str) or not goal.strip():
            raise ValueError(f"steps[{i}].goal is required and must be non-empty text")
        step_id = _text(raw, "id", f"step-{i}", f"steps[{i}].")
        if step_id in seen_ids:
            raise ValueError(f"duplicate step id {step_id!r} at steps[{i}]")
        seen_ids.add(step_id)
        steps.append(Step(id=step_id, goal=goal))

    if not steps:
        raise ValueError("Scenario must include at least one step")

    return Scenario(
        id=_text(data, "id", "scenario"),
        title=_text(data, "title", "Untitled Scenario"),
        description=_text(data, "description", ""),
        roles=roles,
        steps=steps,
        ignored_fields=_ignored_fields(data),
    )
