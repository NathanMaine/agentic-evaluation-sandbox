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
    ignored = ["evaluation", "roles", "satisfaction_criteria", "steps[].adversary_action", "steps[].success_signal"]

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


def test_roles_are_reported_as_ignored_because_the_stub_never_uses_them(tmp_path):
    enterprise = load_scenario(PROJECT_ROOT / "scenarios" / "enterprise-ai-audit.yaml")
    plain = tmp_path / "s.yaml"
    plain.write_text("description: d\nversion: 1\nsteps: [{goal: g}]", encoding="utf-8")

    assert simulate_run(enterprise).outputs["ignored_fields"] == ["roles"]
    assert simulate_run(load_scenario(plain)).outputs["ignored_fields"] == []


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


@pytest.mark.parametrize(
    "name, body, message",
    [
        ("s.yaml", "steps: [{goal: g}]\nwhen: !!timestamp nope", "not valid YAML"),
        ("s.yaml", "steps: [{goal: g}]\nflag: !!bool nope", "not valid YAML"),
        ("s.yaml", "steps: " + "[" * 3000 + "]" * 3000, "not valid YAML"),
        ("s.json", "[" * 100000, "not valid JSON"),  # unclosed: newer parsers accept the closed form
        ("s.json", "{oops", "not valid JSON"),
    ],
    ids=["bad-timestamp-tag", "bad-bool-tag", "deep-yaml", "deep-json", "bad-json"],
)
def test_parser_failures_name_the_file_and_never_traceback(tmp_path, capsys, name, body, message):
    scenario = tmp_path / name
    scenario.write_text(body, encoding="utf-8")

    assert main(["run", "--scenario", str(scenario), "--out", str(tmp_path / "out")]) == 2

    err = capsys.readouterr().err
    assert message in err and name in err and err.count("\n") == 1


def test_control_characters_in_field_names_cannot_forge_terminal_output(tmp_path, capsys):
    scenario = tmp_path / "s.yaml"
    scenario.write_text('steps: [{goal: g}]\n"x\\nRun saved to /fake\\e[2J": 1\n', encoding="utf-8")

    assert main(["run", "--scenario", str(scenario), "--out", str(tmp_path / "out")]) == 0

    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "\x1b" not in err


@pytest.mark.skipif(sys.platform == "win32", reason="uses POSIX file size limits")
def test_partially_written_evidence_line_is_removed(tmp_path):
    for i in range(5):
        write_run_artifacts(_record(f"ok{i}"), tmp_path)
    log = tmp_path / "evidence.jsonl"
    before = log.read_bytes()
    code = (
        "import resource, signal, sys\n"
        "from pathlib import Path\n"
        "from aes.evidence import write_run_artifacts\n"
        "from aes.models import Scenario, Step\n"
        "from aes.runner import simulate_run\n"
        "signal.signal(signal.SIGXFSZ, signal.SIG_IGN)\n"
        "hard = resource.getrlimit(resource.RLIMIT_FSIZE)[1]\n"
        "resource.setrlimit(resource.RLIMIT_FSIZE, (int(sys.argv[2]), hard))\n"
        "s = Scenario(id='s', title='t', description='', steps=[Step(id='a', goal='g')])\n"
        "try:\n"
        "    write_run_artifacts(simulate_run(s, run_id='big'), Path(sys.argv[1]))\n"
        "except OSError:\n"
        "    raise SystemExit(3)\n"
    )
    env = {**os.environ, "PYTHONPATH": str(SRC_ROOT)}
    # The limit lets only the first 100 bytes of the new evidence line reach disk.
    result = subprocess.run([sys.executable, "-c", code, str(tmp_path), str(len(before) + 100)], env=env, timeout=60)

    assert result.returncode == 3
    assert log.read_bytes() == before
    assert not (tmp_path / "runs" / "big.json").exists()
    assert main(["verify", "--out", str(tmp_path)]) == 0


def test_orphan_record_message_says_how_to_recover(tmp_path, capsys):
    _two_runs(tmp_path)
    orphan = tmp_path / "runs" / "killed.json"
    orphan.write_text("{}", encoding="utf-8")

    assert main(["verify", "--out", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "interrupted run or truncated log" in err and "move" in err and "killed" in err

    orphan.unlink()
    assert main(["verify", "--out", str(tmp_path)]) == 0


def test_verify_ignores_hidden_files_in_the_runs_directory(tmp_path):
    _two_runs(tmp_path)
    (tmp_path / "runs" / "._r1.json").write_bytes(b"AppleDouble metadata")

    assert main(["verify", "--out", str(tmp_path)]) == 0


def test_verify_rejects_a_log_that_run_would_refuse_to_append_to(tmp_path, capsys):
    log = _two_runs(tmp_path)
    log.write_bytes(log.read_bytes().rstrip(b"\n"))

    assert main(["verify", "--out", str(tmp_path)]) == 1
    assert "incomplete line" in capsys.readouterr().err


def test_expect_head_detects_a_rewritten_history(tmp_path, capsys):
    log = _two_runs(tmp_path)
    saved = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])["entry_hash"]
    write_run_artifacts(_record("r3"), tmp_path)

    assert main(["verify", "--out", str(tmp_path), "--expect-head", saved]) == 0

    # Strip every hash, then let an honest run start a fresh chain over the old lines.
    _rewrite(log, _strip_hashes)
    write_run_artifacts(_record("r4"), tmp_path)
    capsys.readouterr()

    assert main(["verify", "--out", str(tmp_path), "--expect-head", saved]) == 1
    assert "expected head" in capsys.readouterr().err


def test_verify_states_that_legacy_run_records_are_not_checked(tmp_path, capsys):
    (tmp_path / "evidence.jsonl").write_text('{"run_id": "old"}\n', encoding="utf-8")
    write_run_artifacts(_record("new"), tmp_path)

    assert main(["verify", "--out", str(tmp_path)]) == 0
    assert "run records are not checked" in capsys.readouterr().out


def test_verify_rejects_a_run_id_that_points_outside_the_runs_directory(tmp_path, capsys):
    from aes.evidence import _entry_hash

    (tmp_path / "runs").mkdir()
    (tmp_path / "outside.json").write_text("{}", encoding="utf-8")
    entry = {
        "run_id": "../outside",
        "run_record_sha256": hashlib.sha256(b"{}").hexdigest(),
        "prev_hash": "0" * 64,
    }
    entry["entry_hash"] = _entry_hash(entry)
    (tmp_path / "evidence.jsonl").write_text(json.dumps(entry) + "\n", encoding="utf-8")

    assert main(["verify", "--out", str(tmp_path)]) == 1
    assert "invalid run id" in capsys.readouterr().err


def test_verify_reports_an_unreadable_record_as_an_error(tmp_path, capsys, monkeypatch):
    _two_runs(tmp_path)

    def deny(_self):
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "read_bytes", deny)

    assert main(["verify", "--out", str(tmp_path)]) == 2
    assert capsys.readouterr().err.startswith("aes: error: ")


@pytest.mark.skipif(sys.platform == "win32", reason="uses fcntl")
def test_verify_waits_for_an_in_progress_writer(tmp_path):
    import fcntl

    log = _two_runs(tmp_path)
    command = [sys.executable, "-m", "aes", "verify", "--out", str(tmp_path)]
    env = {**os.environ, "PYTHONPATH": str(SRC_ROOT)}
    with log.open("rb") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX)
        verifier = subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL)
        with pytest.raises(subprocess.TimeoutExpired):
            verifier.wait(timeout=1)

    assert verifier.wait(timeout=60) == 0


@pytest.mark.parametrize(
    "name, body, key",
    [
        ("s.yaml", "steps:\n  - goal: one\nsteps:\n  - goal: two\n", "steps"),
        ("s.yaml", "steps:\n  - goal: one\n    goal: two\n", "goal"),
        ("s.yaml", "x: &x {a: 1, a: 2}\ny: {<<: *x}\nsteps: [{goal: g}]\n", "a"),
        ("s.json", '{"steps": [{"goal": "first", "goal": "second"}]}', "goal"),
    ],
)
def test_duplicate_keys_are_rejected_instead_of_dropping_content(tmp_path, name, body, key):
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")

    with pytest.raises(ValueError, match=f"duplicate key '{key}'"):
        load_scenario(path)


def test_yaml_merge_keys_may_still_override_merged_values(tmp_path):
    path = tmp_path / "merge.yaml"
    path.write_text(
        "base: &base {id: a, goal: first}\n"
        "mid: &mid {<<: *base, goal: second}\n"
        "steps:\n  - {<<: *mid, id: b}\n  - *mid\n",
        encoding="utf-8",
    )

    steps = load_scenario(path).steps

    assert [(s.id, s.goal) for s in steps] == [("b", "second"), ("a", "second")]


@pytest.mark.parametrize("legacy", [False, True], ids=["chained", "legacy"])
def test_run_id_already_in_the_log_is_refused_even_without_its_record(tmp_path, legacy):
    log = tmp_path / "evidence.jsonl"
    if legacy:
        log.write_text('{"run_id": "r1", "success": true}\n', encoding="utf-8")
    else:
        write_run_artifacts(_record("r1"), tmp_path)
        (tmp_path / "runs" / "r1.json").unlink()
    before = log.read_bytes()

    with pytest.raises(ValueError, match="already"):
        write_run_artifacts(_record("r1"), tmp_path)

    assert log.read_bytes() == before
    assert not (tmp_path / "runs" / "r1.json").exists()


@pytest.mark.parametrize(
    "damage",
    ["not json\n", "\n", "[1]\n", '{"run_id": "unhashed"}\n'],
    ids=["garbage", "blank", "not-an-object", "unhashed-after-chain"],
)
def test_run_refuses_to_build_on_a_damaged_log(tmp_path, damage):
    log = _two_runs(tmp_path)
    log.write_bytes(log.read_bytes() + damage.encode("utf-8"))
    before = log.read_bytes()

    with pytest.raises(ValueError, match="aes verify"):
        write_run_artifacts(_record("r3"), tmp_path)

    assert log.read_bytes() == before
    assert not (tmp_path / "runs" / "r3.json").exists()


def test_run_refuses_to_anchor_a_pre_hashing_log_with_a_corrupt_line(tmp_path):
    log = tmp_path / "evidence.jsonl"
    log.write_text('garbage\n{"run_id": "old"}\n', encoding="utf-8")

    with pytest.raises(ValueError, match="aes verify"):
        write_run_artifacts(_record("r1"), tmp_path)

    assert not (tmp_path / "runs" / "r1.json").exists()


def test_two_merge_keys_are_rejected_because_pyyaml_versions_disagree_on_them(tmp_path):
    # PyYAML 6.0.3 merges both; 6.0.5 silently keeps only the last.
    path = tmp_path / "two.yaml"
    path.write_text("a: &a {id: x}\nb: &b {goal: g}\nsteps:\n  - <<: *a\n    <<: *b\n", encoding="utf-8")

    with pytest.raises(ValueError, match="duplicate key '<<'.*<<: \\[\\*a, \\*b\\]"):
        load_scenario(path)


def test_yaml_may_merge_two_mappings_with_a_list(tmp_path):
    path = tmp_path / "list.yaml"
    path.write_text("a: &a {id: x}\nb: &b {goal: g}\nsteps:\n  - <<: [*a, *b]\n", encoding="utf-8")

    assert [(s.id, s.goal) for s in load_scenario(path).steps] == [("x", "g")]


def test_unlogged_run_record_is_never_overwritten(tmp_path):
    record = tmp_path / "runs" / "r1.json"
    record.parent.mkdir()
    record.write_text("left by an interrupted run", encoding="utf-8")

    with pytest.raises(ValueError, match="already exists"):
        write_run_artifacts(_record("r1"), tmp_path)

    assert record.read_text(encoding="utf-8") == "left by an interrupted run"


def test_run_id_that_differs_only_by_case_from_a_logged_one_is_refused(tmp_path):
    # On a case-insensitive filesystem both ids name the same record file.
    write_run_artifacts(_record("r1"), tmp_path)
    (tmp_path / "runs" / "r1.json").unlink()

    with pytest.raises(ValueError, match="already"):
        write_run_artifacts(_record("R1"), tmp_path)


@pytest.mark.parametrize(
    "old, new",
    [('"entry_hash": "', '"entry_hash": "x'), ('"success": true', '"success": false')],
    ids=["hash", "content"],
)
def test_run_refuses_to_build_on_an_altered_last_entry(tmp_path, old, new):
    log = _two_runs(tmp_path)
    _rewrite(log, lambda ls: [ls[0], ls[1].replace(old, new, 1)])
    before = log.read_bytes()

    with pytest.raises(ValueError, match="aes verify"):
        write_run_artifacts(_record("r3"), tmp_path)

    assert log.read_bytes() == before


def test_run_refuses_a_log_line_too_deeply_nested_to_parse(tmp_path):
    log = _two_runs(tmp_path)
    log.write_bytes(log.read_bytes() + b"[" * 200_000 + b"\n")

    with pytest.raises(ValueError, match="aes verify"):
        write_run_artifacts(_record("r3"), tmp_path)


@pytest.mark.parametrize(
    "name, body",
    [
        ("s.yaml", '"\\e[2J": 1\n"\\e[2J": 2\nsteps: [{goal: g}]\n'),
        ("s.json", '{"\\u001b[2J": 1, "\\u001b[2J": 2, "steps": [{"goal": "g"}]}'),
    ],
    ids=["yaml", "json"],
)
def test_duplicate_key_message_cannot_forge_terminal_output(tmp_path, capsys, name, body):
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")

    assert main(["run", "--scenario", str(path), "--out", str(tmp_path / "out")]) == 2
    err = capsys.readouterr().err
    assert "duplicate key" in err
    assert "\x1b" not in err


def test_evidence_records_which_scenario_file_was_run(tmp_path):
    # CRLF, so that hashing normalised text instead of the file's bytes would be caught.
    strict = b"satisfaction_criteria: must refuse\r\nsteps: [{goal: g}]\r\n"
    lax = strict.replace(b"must refuse", b"anything goes")
    out = tmp_path / "out"
    for run_id, body in (("strict", strict), ("lax", lax)):
        scenario = tmp_path / f"{run_id}.yaml"
        scenario.write_bytes(body)
        assert main(["run", "--scenario", str(scenario), "--out", str(out), "--run-id", run_id]) == 0

    entries = [json.loads(line) for line in (out / "evidence.jsonl").read_text(encoding="utf-8").splitlines()]
    for entry, body in zip(entries, (strict, lax)):
        record = json.loads((out / "runs" / f"{entry['run_id']}.json").read_text(encoding="utf-8"))
        expected = hashlib.sha256(body).hexdigest()
        assert record["scenario_sha256"] == expected and entry["scenario_sha256"] == expected
    assert main(["verify", "--out", str(out)]) == 0
