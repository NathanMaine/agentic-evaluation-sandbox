import hashlib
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


def _two_runs(out_dir):
    write_run_artifacts(_record("r1"), out_dir)
    write_run_artifacts(_record("r2"), out_dir)
    return out_dir / "evidence.jsonl"


def test_evidence_entries_form_a_verifiable_hash_chain(tmp_path, capsys):
    log = _two_runs(tmp_path)

    first, second = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    record_bytes = (tmp_path / "runs" / "r1.json").read_bytes()
    assert first["prev_hash"] == "0" * 64
    assert second["prev_hash"] == first["entry_hash"]
    assert first["run_record_sha256"] == hashlib.sha256(record_bytes).hexdigest()

    assert main(["verify", "--out", str(tmp_path)]) == 0
    assert second["entry_hash"] in capsys.readouterr().out


def _rewrite(path, change):
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text("".join(change(lines)), encoding="utf-8")


def _strip_hashes(lines):
    keys = ("entry_hash", "prev_hash", "run_record_sha256")
    return [json.dumps({k: v for k, v in json.loads(x).items() if k not in keys}) + "\n" for x in lines]


TAMPERING = {
    "edit-entry": lambda out, log: _rewrite(log, lambda ls: [ls[0].replace('"success": true', '"success": false'), ls[1]]),
    "drop-first-entry": lambda out, log: _rewrite(log, lambda ls: ls[1:]),
    "drop-last-entry": lambda out, log: _rewrite(log, lambda ls: ls[:1]),
    "reorder": lambda out, log: _rewrite(log, lambda ls: ls[::-1]),
    "forged-unhashed-line": lambda out, log: _rewrite(log, lambda ls: ls + ['{"run_id": "r3"}\n']),
    "strip-all-hashes": lambda out, log: _rewrite(log, _strip_hashes),
    "duplicate-key": lambda out, log: _rewrite(log, lambda ls: ['{"success": false, ' + ls[0][1:], ls[1]]),
    "garbage-line": lambda out, log: _rewrite(log, lambda ls: ls + ["not json\n"]),
    "edit-run-record": lambda out, log: (out / "runs" / "r1.json").write_text("{}", encoding="utf-8"),
    "delete-run-record": lambda out, log: (out / "runs" / "r1.json").unlink(),
    "delete-log": lambda out, log: log.unlink(),
}


@pytest.mark.parametrize("tamper", TAMPERING.values(), ids=TAMPERING.keys())
def test_verify_detects_tampering(tmp_path, capsys, tamper):
    log = _two_runs(tmp_path)
    tamper(tmp_path, log)

    assert main(["verify", "--out", str(tmp_path)]) == 1
    assert capsys.readouterr().err.startswith("aes: verify failed: ")


def test_log_written_before_hashing_is_anchored_by_the_next_run(tmp_path, capsys):
    log = tmp_path / "evidence.jsonl"
    log.write_text('{"run_id": "old", "success": true}\n', encoding="utf-8")
    write_run_artifacts(_record("new"), tmp_path)

    assert main(["verify", "--out", str(tmp_path)]) == 0
    assert "1 earlier entry" in capsys.readouterr().out

    _rewrite(log, lambda ls: [ls[0].replace("true", "false"), ls[1]])
    assert main(["verify", "--out", str(tmp_path)]) == 1


def test_appending_to_a_truncated_log_is_refused(tmp_path):
    log = tmp_path / "evidence.jsonl"
    log.write_text('{"run_id": "cut', encoding="utf-8")

    with pytest.raises(ValueError, match="incomplete line"):
        write_run_artifacts(_record("r1"), tmp_path)

    assert log.read_text(encoding="utf-8") == '{"run_id": "cut'
    assert not (tmp_path / "runs" / "r1.json").exists()


def test_failure_after_the_record_is_written_rolls_it_back(tmp_path, monkeypatch):
    def fail(_entry):
        raise OSError("disk full")

    monkeypatch.setattr("aes.evidence._entry_hash", fail)

    with pytest.raises(OSError, match="disk full"):
        write_run_artifacts(_record("r1"), tmp_path)

    assert not (tmp_path / "runs" / "r1.json").exists()


def test_concurrent_writers_keep_one_unbroken_chain(tmp_path):
    code = (
        "import sys\n"
        "from pathlib import Path\n"
        "from aes.evidence import write_run_artifacts\n"
        "from aes.models import Scenario, Step\n"
        "from aes.runner import simulate_run\n"
        "s = Scenario(id='s', title='t', description='', steps=[Step(id='a', goal='g')])\n"
        "sys.stdin.read()\n"  # wait so that all writers start together
        "for _ in range(25):\n"
        "    write_run_artifacts(simulate_run(s), Path(sys.argv[1]))\n"
    )
    env = {**os.environ, "PYTHONPATH": str(SRC_ROOT)}
    workers = [
        subprocess.Popen([sys.executable, "-c", code, str(tmp_path)], env=env, stdin=subprocess.PIPE)
        for _ in range(8)
    ]
    for worker in workers:
        worker.stdin.close()
    assert [worker.wait(timeout=120) for worker in workers] == [0] * 8

    assert len((tmp_path / "evidence.jsonl").read_text(encoding="utf-8").splitlines()) == 200
    assert main(["verify", "--out", str(tmp_path)]) == 0
