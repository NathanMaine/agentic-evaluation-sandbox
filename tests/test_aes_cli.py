import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

# Allow running tests without installing the package globally
PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
sys.path.append(str(SRC_ROOT))

from aes.cli import main  # noqa: E402
from aes.evidence import write_run_artifacts  # noqa: E402
from aes.loader import load_scenario  # noqa: E402
from aes.models import Scenario, Step  # noqa: E402
from aes.runner import simulate_run  # noqa: E402


def test_run_creates_outputs(tmp_path):
    scenario = Path(__file__).parent / "fixtures" / "example.yaml"
    out_dir = tmp_path / "out"

    exit_code = main(["run", "--scenario", str(scenario), "--out", str(out_dir)])

    assert exit_code == 0
    run_files = list((out_dir / "runs").glob("*.json"))
    assert run_files, "expected a run artifact"

    evidence = out_dir / "evidence.jsonl"
    assert evidence.exists()

    data = json.loads(run_files[0].read_text())
    assert data["steps"], "steps should be recorded"
    assert data["success"] is True


def _record(run_id=None):
    scenario = Scenario(id="s", title="t", description="", steps=[Step(id="a", goal="g")])
    return simulate_run(scenario, run_id=run_id)


@pytest.mark.parametrize("run_id", ["../../escaped", "a/b", "a\\b", "..", ".hidden", "", "a\nb", "x" * 129])
def test_unsafe_run_id_is_rejected_and_writes_nothing(tmp_path, run_id):
    out_dir = tmp_path / "nested" / "out"

    with pytest.raises(ValueError, match="run id"):
        write_run_artifacts(_record(run_id), out_dir)

    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


def test_reusing_a_run_id_does_not_overwrite_evidence(tmp_path):
    run_path, evidence_path = write_run_artifacts(_record("r1"), tmp_path)
    original_run = run_path.read_bytes()
    original_log = evidence_path.read_bytes()

    with pytest.raises(ValueError, match="already exists"):
        write_run_artifacts(_record("r1"), tmp_path)

    assert run_path.read_bytes() == original_run
    assert evidence_path.read_bytes() == original_log


def test_failed_evidence_append_leaves_no_orphan_run_record(tmp_path):
    (tmp_path / "evidence.jsonl").mkdir()  # forces the append to fail

    with pytest.raises(OSError):
        write_run_artifacts(_record("r1"), tmp_path)

    assert not (tmp_path / "runs" / "r1.json").exists()


@pytest.mark.parametrize(
    "body, message",
    [
        ('steps: ["just a string"]', "steps[1] must be a mapping"),
        ("steps: {id: a, goal: g}", "'steps' must be a list"),
        ("roles: [Doer]\nsteps: [{goal: g}]", "roles[1] must be a mapping"),
        ("roles: Doer\nsteps: [{goal: g}]", "'roles' must be a list"),
        ("steps: []", "at least one step"),
        ("steps: [{}]", "steps[1].goal"),
        ("steps: [{id: a, gaol: typo}]", "steps[1].goal"),
        ("steps: [{id: a, goal: null}]", "steps[1].goal"),
        ("steps: [{id: a, goal: '  '}]", "steps[1].goal"),
        ("steps: [{id: a, goal: [x]}]", "steps[1].goal"),
        ("steps: [{id: {x: 1}, goal: g}]", "steps[1].id"),
        ("steps: [{id: a, goal: g}, {id: a, goal: h}]", "duplicate step id"),
        ("steps: [{id: step-2, goal: g}, {goal: h}]", "duplicate step id"),
        ("title: [x]\nsteps: [{goal: g}]", "'title'"),
    ],
)
def test_invalid_scenario_is_rejected_with_a_specific_message(tmp_path, body, message):
    path = tmp_path / "bad.yaml"
    path.write_text(body, encoding="utf-8")

    with pytest.raises(ValueError) as excinfo:
        load_scenario(path)

    assert message in str(excinfo.value)


@pytest.mark.parametrize("path", sorted((PROJECT_ROOT / "scenarios").glob("*.yaml")), ids=lambda p: p.name)
def test_shipped_scenarios_load(path):
    assert load_scenario(path).steps


def test_run_does_not_depend_on_the_platform_default_encoding(tmp_path):
    scenario = tmp_path / "s.yaml"
    scenario.write_text('title: "caf\u00e9 \u2014 audit"\nsteps: [{goal: g}]\n', encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(SRC_ROOT)}

    # EncodingWarning is raised by any text read or write that omits an encoding.
    result = subprocess.run(
        [sys.executable, "-X", "warn_default_encoding", "-W", "error::EncodingWarning",
         "-m", "aes", "run", "--scenario", str(scenario), "--out", str(tmp_path / "out"), "--run-id", "enc"],
        env=env, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )

    assert result.returncode == 0, result.stderr
    record = json.loads((tmp_path / "out" / "runs" / "enc.json").read_text(encoding="utf-8"))
    assert record["scenario_title"] == "caf\u00e9 \u2014 audit"


GOOD = "steps: [{id: a, goal: g}]"


@pytest.mark.parametrize(
    "body, extra_args, message",
    [
        (None, [], "No such file"),
        ("id: [oops", [], "not valid YAML"),
        ("", [], "JSON/YAML object"),
        ("steps: [{}]", [], "steps[1].goal"),
        (GOOD, ["--run-id", "../x"], "invalid run id"),
    ],
    ids=["missing-file", "bad-yaml", "empty-file", "invalid-step", "bad-run-id"],
)
def test_cli_reports_expected_errors_in_one_line(tmp_path, capsys, body, extra_args, message):
    scenario = tmp_path / "s.yaml"
    if body is not None:
        scenario.write_text(body, encoding="utf-8")
    out_dir = tmp_path / "out"

    exit_code = main(["run", "--scenario", str(scenario), "--out", str(out_dir), *extra_args])

    captured = capsys.readouterr()
    assert exit_code == 2
    assert captured.out == ""
    assert captured.err.startswith("aes: error: ")
    assert captured.err.count("\n") == 1
    assert message in captured.err
    assert not out_dir.exists()


def test_cli_reports_unusable_output_directory(tmp_path, capsys):
    scenario = tmp_path / "s.yaml"
    scenario.write_text(GOOD, encoding="utf-8")
    (tmp_path / "out").write_text("a file, not a directory", encoding="utf-8")

    exit_code = main(["run", "--scenario", str(scenario), "--out", str(tmp_path / "out")])

    err = capsys.readouterr().err
    assert exit_code == 2
    assert err.startswith("aes: error: ") and err.count("\n") == 1


def test_stub_run_discloses_that_nothing_was_evaluated(tmp_path, capsys):
    scenario = PROJECT_ROOT / "scenarios" / "dark-factory-fault-escalation.yaml"
    ignored = ["evaluation", "satisfaction_criteria", "steps[].adversary_action", "steps[].success_signal"]

    exit_code = main(["run", "--scenario", str(scenario), "--out", str(tmp_path), "--run-id", "r1"])

    assert exit_code == 0
    record = json.loads((tmp_path / "runs" / "r1.json").read_text(encoding="utf-8"))
    evidence = json.loads((tmp_path / "evidence.jsonl").read_text(encoding="utf-8"))
    assert record["outputs"]["score"]["evaluated"] is False
    assert record["outputs"]["ignored_fields"] == ignored
    assert evidence["outputs"] == record["outputs"]
    assert all(step["evaluated"] is False for step in record["steps"])
    assert "no agent was executed" in record["notes"]

    err = capsys.readouterr().err
    assert "no agent was evaluated" in err
    assert all(name in err for name in ignored)


def test_fully_consumed_scenario_reports_no_ignored_fields():
    scenario = load_scenario(PROJECT_ROOT / "scenarios" / "enterprise-ai-audit.yaml")

    assert simulate_run(scenario).outputs["ignored_fields"] == []
