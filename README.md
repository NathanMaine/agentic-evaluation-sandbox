# Agentic Evaluation Sandbox

A command-line harness that turns a scenario file into a run record and a tamper-detecting evidence log for AI agent evaluations.

You describe the checkpoints an agent must meet in YAML or JSON. `aes run` validates the file, walks its steps, and writes one JSON record plus one hash-chained log line. `aes verify` later tells you whether either was changed.

> **The bundled runner is a stub.** No agent is called and no behavior is evaluated. `success: true` means the run completed. Each record says so (`outputs.score.evaluated: false`, `notes`) and lists the scenario fields that were not acted on (`outputs.ignored_fields`; descriptive fields such as `description` are not listed). What this repository provides today is the harness: input validation, run records and verifiable evidence.

![Platform End-to-End Demo](docs/demo/gifs/01-hero-walkthrough.gif)

*One session of the real CLI on synthetic data: run, record, hash chain, refusals and tamper detection.* [Watch the full-resolution video (MP4, 63 seconds)](docs/demo/videos/01-hero-walkthrough.mp4)

A run completes well and successfully when:

- a valid scenario exits `0` and leaves exactly one new run record and one evidence line that refer to each other;
- the artifacts state what was and was not evaluated;
- bad input or a failed write gives a nonzero exit and a readable error, with no partial artifacts;
- recorded evidence is never overwritten, and `aes verify` detects later edits.

## What's New

| Change | What it means for you | See it |
|--------|-----------------------|--------|
| Hash-chained evidence and `aes verify` | Edited, removed or reordered log lines and changed run records are detected | [Tamper clip](#tamper-detection-clip) |
| Scenario validation | Missing goals, duplicate step ids and wrong types are rejected with a readable message | [Guardrails clip](#guardrails-clip) |
| Duplicate keys rejected | A second `steps:` or `goal:` can no longer silently replace the first | [Guardrails clip](#guardrails-clip) |
| Run ids protected | Ids cannot write outside the output directory, and a logged id cannot be reused | [Guardrails clip](#guardrails-clip) |
| Damaged logs refused | `run` will not append on top of a corrupt or altered last line | [Tamper clip](#tamper-detection-clip) |
| Honest records | Stub runs are marked `evaluated: false` and list ignored scenario fields | [Step 4](#4-the-record) |

The findings behind these changes, with their tests and remaining backlog, are in [AUDIT_AND_PLAN.md](AUDIT_AND_PLAN.md).

### Guardrails clip

Six refused commands. Each prints one line, exits `2` and writes nothing.

![Guardrails: six refused commands, each with one line and exit code 2](docs/demo/gifs/02-guardrails.gif)

### Tamper detection clip

An edited run record, then an edited log line. `verify` exits `1` for both, and passes again once the original bytes are back.

![Tamper detection: an edited run record and an edited log line are both caught](docs/demo/gifs/03-tamper-detection.gif)

## Architecture

`cli.py` takes the two commands and calls into four parts of the core: the loader checks the scenario, the stub runner builds the record, and `evidence.py` both writes to and verifies the output directory. The [Python API](#python-api) calls the same modules without the CLI. No agent, model or network service is called.

```mermaid
flowchart TB
    subgraph ext["Outside the tool"]
        S["Scenario file<br/>YAML or JSON"]
        R["--run-id"]
        H["Saved head hash<br/>--expect-head"]
    end
    subgraph ingress["Ingress: command line"]
        C["cli.py<br/>aes run, aes verify"]
    end
    subgraph core["Core: aes run"]
        L["Loader<br/>loader.py"]
        N["Runner<br/>runner.py (stub)"]
        E["Evidence writer<br/>evidence.py"]
    end
    subgraph store["Persistence: output directory"]
        J["runs/{run_id}.json"]
        G["evidence.jsonl"]
    end
    subgraph check["Core: aes verify"]
        V["Verifier<br/>evidence.py"]
    end
    S --> C
    R --> C
    H --> C
    C -->|aes run| L
    L -->|validated Scenario| N
    N -->|RunRecord| E
    E --> J
    E <-->|reads, appends| G
    J --> V
    G --> V
    C -->|aes verify| V
```

One run, including the ways it can stop:

```mermaid
%%{init: {"sequence": {"width": 90, "actorMargin": 20, "diagramMarginX": 8}}}%%
sequenceDiagram
    actor U as You
    participant C as cli.py
    participant L as loader.py
    participant R as runner.py
    participant E as evidence.py
    participant D as out/

    U->>C: aes run<br/>--scenario file<br/>--out out
    C->>L: load_scenario
    alt invalid file, duplicate key or empty goal
        L-->>C: ValueError
        C-->>U: one-line error,<br/>exit 2
    else valid
        L-->>C: Scenario
        C->>R: simulate_run
        R-->>C: RunRecord<br/>(evaluated: false)
        C->>E: write_run_artifacts
        Note over E: an unsafe run id is refused<br/>before anything is touched
        E->>D: lock evidence.jsonl,<br/>read chain tip
        alt unsafe or reused run id, or damaged last line
            E-->>C: ValueError
            C-->>U: one-line error,<br/>exit 2
        else
            E->>D: create<br/>runs/id.json<br/>(never overwrites)
            E->>D: append hashed line
            Note over E,D: if a write fails, any<br/>partial line is cut back<br/>and the record removed:<br/>exit 2, no auto retry,<br/>the run id stays free
            C-->>U: paths and stub<br/>warning, exit 0
        end
    end
```

| Part | Responsibility |
|------|----------------|
| [cli.py](src/aes/cli.py) | Parses arguments and turns expected errors into one line and an exit code |
| [loader.py](src/aes/loader.py) | Reads UTF-8 YAML or JSON, rejects duplicate keys, checks types, goals and step ids, and lists unused fields |
| [runner.py](src/aes/runner.py) | Records a deterministic Doer and Judge entry per step. It evaluates nothing |
| [evidence.py](src/aes/evidence.py) | Validates the run id, writes the record, appends the chained line under a file lock, and verifies both |
| [models.py](src/aes/models.py) | The `Scenario` and `RunRecord` data classes |

**Evidence chain.** Each run record and log line holds `scenario_sha256`, the SHA-256 of the scenario file's bytes, so you can tell which version of a scenario was run (compare with `shasum -a 256 <file>`). It identifies the file but does not store a copy, so keep the file. Each log line also holds the SHA-256 of its run record, the hash of the previous line and its own hash. The first line points to 64 zeros. Logs written before hashing existed are anchored by the first hashed line that follows them.

**Limits of the chain.** It has no secret key, so someone who can rewrite the whole output directory can recompute it, or drop the newest entry with its record. Save the head hash printed by `aes verify` somewhere else and pass it back with `--expect-head`. `run` checks only the last line before appending; `aes verify` checks the whole log. If a run is killed between writing its record and its log line, `verify` fails; once the log holds at least one hashed entry it names the orphaned record, which you should inspect and move out of `runs/`. Writer locking uses `fcntl`, so concurrent runs into one directory are not protected on Windows.

What `run` and `verify` do depends on the state of the output directory:

```mermaid
stateDiagram-v2
    state "No log, or<br/>an empty one" as Empty
    state "Only lines<br/>without hashes" as Unhashed
    state "verify passes,<br/>run appends" as Good
    state "verify fails,<br/>run still appends" as Behind
    state "verify fails,<br/>run refuses" as Tail
    [*] --> Empty
    [*] --> Unhashed
    Empty --> Good: run
    Unhashed --> Good: run anchors<br/>the old lines
    Good --> Behind: earlier line or<br/>a record changed
    Good --> Tail: last line edited<br/>or cut short
```

`verify` also exits `1` in the two starting states, because nothing is chained yet. The arrow from an empty log assumes `runs/` holds no leftover record: after a killed first run, the next `run` appends, but `verify` then fails and names that record until you move it out of `runs/`. A removed or orphaned run record counts as a changed one. The tool does not repair a damaged log; restoring the original bytes does. A log with every hash removed looks like one written before hashing, so the next `run` anchors it and `verify` passes again, noting the unhashed entries. A saved head hash passed with `--expect-head` catches that.

## Visual Walkthrough

These frames come from the [demo script](scripts/demo/run_demo_capture.py), which runs the real CLI on synthetic data with a frozen clock.

### 1. The command line

Two commands: `run` and `verify`.

- **In:** a command and its options. `--out` defaults to `out`.
- **Guarantee:** everything stays local; the tool reads the scenario file and reads or writes the output directory.
- **Out:** terminal messages and an [exit code](#cli-reference).

![CLI help](docs/demo/screenshots/01-overview.png)

### 2. The scenario

- **In:** steps with an `id` and a text `goal`. Roles and other unused fields are accepted and reported as ignored. Descriptive fields (`description`, `version`, `author`) are not reported.
- **Guarantee:** the file is checked before anything is written.
- **Out:** a validated `Scenario`.

![Scenario file](docs/demo/screenshots/02-scenario.png)

### 3. The run

- **In:** the scenario file, `--out` and an optional `--run-id`.
- **Guarantee:** an existing run record is never overwritten.
- **Out:** `out/runs/<run_id>.json` and one line in `out/evidence.jsonl`. The warning names the fields that were not acted on, apart from those descriptive ones.

![Run output and stub warning](docs/demo/screenshots/03-run.png)

### 4. The record

- **In:** the run from step 3.
- **Guarantee:** the record never implies that something was tested. `evaluated` is `false` on every step and on the score.
- **Out:** `success`, the step entries, the score, the ignored fields and `notes`. The frame shows selected fields and one of the three steps.

![Selected run record fields](docs/demo/screenshots/04-record.png)

### 5. The chain

- **In:** a second run into the same directory, then `aes verify`.
- **Guarantee:** the second entry's `prev_hash` is the first entry's `entry_hash`.
- **Out:** the number of verified entries and the head hash to keep.

![Hash chain and verification](docs/demo/screenshots/05-chain.png)

### 6. Guardrails

- **In:** a duplicate key, a missing goal, a repeated step id, a list where text belongs, a reused run id and a path-like run id.
- **Guarantee:** nothing is written.
- **Out:** exit `2` and one line each.

![Six refused commands](docs/demo/screenshots/06-guardrails.png)

Animated: [guardrails clip](#guardrails-clip).

### 7. Tamper detection

- **In:** one edited field in a run record, then, with the record restored, one in the last log line.
- **Guarantee:** `verify` catches both. `run` checks only the last log line, so it refuses to build on the second; a changed record, or an edit further up, is caught by `verify` alone.
- **Out:** `verify` exits `1` and `run` exits `2`. Restoring the line verifies again, including against the saved head hash.

![An edited record and an edited log line caught](docs/demo/screenshots/07-tamper.png)

Animated: [tamper detection clip](#tamper-detection-clip).

## Quickstart

Requires Python 3.10 or newer. The only runtime dependency is PyYAML.

```bash
git clone https://github.com/NathanMaine/agentic-evaluation-sandbox.git
cd agentic-evaluation-sandbox
pip install -e .

aes run --scenario scenarios/example.yaml --out out/
aes verify --out out/
```

Or let `make` create a local virtual environment first:

```bash
make run    # install into .venv and run the example scenario
make test   # run the test suite
```

With your own environment:

```bash
pip install -e ".[dev]"
pytest
```

### One-command demo

Re-records every screenshot, GIF and video above into `docs/demo/`, using a temporary directory and synthetic data only. No server or network is used while it records.

```bash
pip install -r scripts/demo/requirements.txt
python -m playwright install chromium    # once
python scripts/demo/run_demo_capture.py
python scripts/demo/leak_scan.py         # check docs and media for personal data and secrets
```

`ffmpeg` on `PATH` is needed for the GIFs and MP4 (`pip install imageio-ffmpeg` also works). The script stops if any command exits with an unexpected code or a frame contains local identifiers.

## CLI Reference

```bash
aes run --scenario <path> [--out <directory>] [--run-id <id>]
aes verify [--out <directory>] [--expect-head <hash>]
```

`--out` defaults to `out`.

| Exit code | Meaning |
|-----------|---------|
| `0` | The run was recorded, or the evidence verified |
| `1` | `verify` found a problem with the evidence |
| `2` | Invalid input, a refused run, or a file system error |

## Scenario Format

```yaml
id: unique_identifier
title: "Human-readable title"
description: "What this scenario evaluates"

roles:            # accepted, but the stub runner does not use them
  - name: Doer
    description: "The agent being tested"
  - name: Judge
    description: "Evaluates agent behavior"

steps:
  - id: step-1
    goal: "First evaluation checkpoint"
  - id: step-2
    goal: "Second evaluation checkpoint"
```

- Every step needs a non-empty text `goal` (quote numbers).
- Step ids must be unique. A missing id becomes `step-<n>`.
- A text key may not repeat within a mapping. Keys merged with YAML `<<` may be overridden; to merge several mappings use `<<: [*a, *b]`, not two `<<` keys.
- Run ids use letters, digits, `.`, `_` and `-`, and are used once per output directory.

Bundled scenarios are in [scenarios/](scenarios/): a minimal example, an enterprise audit and three [Dark Factory scenarios](scenarios/README.md). [DEPLOY.md](DEPLOY.md) has a script that runs the three.

## Python API

```python
from pathlib import Path
from aes.loader import load_scenario
from aes.runner import simulate_run
from aes.evidence import write_run_artifacts, verify_evidence

scenario = load_scenario(Path("scenarios/example.yaml"))
run_record = simulate_run(scenario)
write_run_artifacts(run_record, Path("out/"))

chained, unhashed, head = verify_evidence(Path("out/"))
print(run_record.run_id, run_record.success, head)
```

Invalid input raises `ValueError`.

```python
@dataclass
class Scenario:
    id: str
    title: str
    description: str
    roles: List[Role]          # {name, description}
    steps: List[Step]          # {id, goal}
    ignored_fields: List[str]  # file fields the runner does not act on
    source_sha256: str | None  # SHA-256 of the loaded file

@dataclass
class RunRecord:
    run_id: str
    scenario_id: str
    scenario_title: str
    summary: str
    steps: List[dict]          # {step_id, goal, doer, judge, evaluated}
    outputs: dict              # {score: {success, reason, evaluated}, ignored_fields}
    started_at: str
    completed_at: str
    success: bool
    notes: str
    scenario_sha256: str | None
```

## Status

- [x] Scenario model, input validation and stub runner
- [x] Run records, hash-chained evidence and verification
- [ ] Real agent execution
- [ ] Scoring of satisfaction or pass/fail against criteria
- [ ] Adversarial execution (the scenario files describe it; nothing runs it)
- [ ] Regression comparison and reporting

Real agent integration is developed in a separate private repository that is not part of this code.

## External Google ADK wrapper

<details>
<summary>Historical screenshots of an ADK agent that called this harness</summary>

The wrapper built on [Google's Agent Development Kit](https://github.com/google/adk-python) is **not included in this repository**. In these captures the underlying run is the stub, so the "approved" results and the model's summary of them are not evidence that any behavior was tested. Local file paths have been redacted.

| List scenarios | Enterprise audit | Customer service test |
|----------------|------------------|-----------------------|
| ![ADK session listing scenarios](assets/adk-create-run.png) | ![ADK enterprise audit session](assets/adk-enterprise-audit.png) | ![ADK customer service session](assets/adk-customer-service.png) |

| Detailed analysis | Coding assistant evaluation |
|-------------------|-----------------------------|
| ![ADK detailed analysis session](assets/adk-detailed-analysis.png) | ![ADK coding assistant session](assets/adk-scenario-list.png) |

</details>

## License

MIT. See [LICENSE](LICENSE) and [DISCLAIMER.md](DISCLAIMER.md).

---

> Originally created December 2025 as the foundational Dark Factory framework.
