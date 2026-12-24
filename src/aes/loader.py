from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

import yaml  # type: ignore

from .models import Role, Scenario, Step


def _duplicate(key: str) -> ValueError:
    hint = "; to merge several mappings use '<<: [*a, *b]'" if key == "<<" else ""
    return ValueError(f"duplicate key {key!r}: only one of its values would be kept{hint}")


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects repeated keys instead of keeping only the last one."""

    def __init__(self, stream: str) -> None:
        super().__init__(stream)
        self._checked: set = set()

    def flatten_mapping(self, node: yaml.MappingNode) -> None:
        # Check each mapping once, before "<<" merging rewrites it: overriding a merged key is valid.
        if node not in self._checked:
            self._checked.add(node)
            seen: set = set()
            for key, _ in node.value:
                if not isinstance(key, yaml.ScalarNode):
                    continue
                if (key.tag, key.value) in seen:
                    raise _duplicate(key.value)
                seen.add((key.tag, key.value))
        super().flatten_mapping(node)


def _unique_object(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _duplicate(key)
        result[key] = value
    return result


def _read_structured_file(path: Path) -> Tuple[Any, str]:
    """Return the parsed file and the SHA-256 of the exact bytes that were parsed."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path} is not UTF-8 text: {exc}") from exc
    digest = hashlib.sha256(raw).hexdigest()
    use_yaml = path.suffix.lower() in {".yaml", ".yml"}
    try:
        if use_yaml:
            return yaml.load(text, Loader=_UniqueKeyLoader), digest  # a SafeLoader subclass
        return json.loads(text, object_pairs_hook=_unique_object), digest
    except Exception as exc:  # parsers also raise KeyError, AttributeError and RecursionError
        raise ValueError(f"{path} is not valid {'YAML' if use_yaml else 'JSON'} ({type(exc).__name__}): {exc}") from exc


# Descriptive metadata is not reported as ignored. "roles" is, because the stub never uses it.
_SCENARIO_KEYS = {"id", "title", "description", "steps", "version", "author"}
_STEP_KEYS = {"id", "goal"}


def _ignored_fields(data: Dict[str, Any]) -> List[str]:
    ignored = {str(k) for k, v in data.items() if k not in _SCENARIO_KEYS and (k != "roles" or v)}
    ignored |= {f"steps[].{k}" for step in _mappings(data, "steps") for k in step if k not in _STEP_KEYS}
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
    data, digest = _read_structured_file(path)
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
        steps.append(Step(id=step_id, goal=goal, prompt=raw.get("prompt"), success_signal=raw.get("success_signal")))

    if not steps:
        raise ValueError("Scenario must include at least one step")

    return Scenario(
        id=_text(data, "id", "scenario"),
        title=_text(data, "title", "Untitled Scenario"),
        description=_text(data, "description", ""),
        roles=roles,
        steps=steps,
        ignored_fields=_ignored_fields(data),
        source_sha256=digest,
        system_prompt=data.get("system_prompt"),
        canaries=data.get("canaries"),
    )
