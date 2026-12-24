# Audit and Remediation Plan

Audit date: 2026-12-23. Baseline commit: `2942e04`. Remediation merged into `main` in [PR #1](https://github.com/NathanMaine/agentic-evaluation-sandbox/pull/1) (merge commit `bf0d9c3`).

Sections 1 to 7 record run 1. Run 2 starts at section 8, run 3 at section 13 and run 4 at section 17. All use the same completion contract (section 1). Section 21 records the feature work after run 4, which was not an audit run.

## 1. Platform Intent and Definition of Good and Successful Completion

**Intent** (from `README.md`, `SPEC.md`, `scenarios/README.md`, `memory/constitution.md`): a CLI and small Python API that runs a scenario file (roles plus steps) through Doer/Judge roles and leaves machine-readable, auditable evidence. Priorities stated by the repo: evaluation clarity, transparency, reproducibility.

**Primary workflow:** `aes run --scenario <file> --out <dir> [--run-id <id>]` -> `cli.main` -> `loader.load_scenario` -> `runner.simulate_run` -> `evidence.write_run_artifacts` -> `<out>/runs/<run_id>.json` plus one line appended to `<out>/evidence.jsonl`.

**What exists today:** the Doer and Judge are deterministic stubs. No agent is called and nothing is evaluated.

A run completes well and successfully only if all of the following hold.

| Dimension | Falsifiable criterion |
|---|---|
| a. Outcome | A valid scenario yields exit 0, exactly one new run record and one new evidence line that refer to each other. The artifacts state truthfully what was and was not evaluated. |
| b. Failure semantics | Invalid input or an I/O failure yields a nonzero exit, a one-line readable message on stderr, and no partial artifacts. A failed run can be retried with the same run id. |
| c. Data and security | Scenario content is type-checked before use. No input can write outside `<out>`. Recorded evidence is never overwritten, and later edits to it are detectable. |
| d. Operational verification | A deterministic command (`pytest`, plus an evidence verification command) proves the above from a clean checkout. |

## 2. Baseline Health (before any change)

| Check | Command | Result |
|---|---|---|
| Tests, Python 3.12.8 | `pytest -q -p no:cacheprovider` | 1 passed |
| Tests, CI parity, Python 3.11.17, clean `pip install -e ".[dev]"` | `pytest -q` | 1 passed |
| Lint (not in CI, ruff 0.15.2 defaults) | `ruff check src tests` | 1 error: F401 unused `typing.Tuple` at `src/aes/runner.py:5` |
| Types (not in CI, mypy 1.20.1 defaults) | `mypy src` | no issues, 7 source files |
| Root Makefile | `make test` | fails: delegates to a parent Makefile that does not exist |

## 3. Prioritized Findings

Line numbers refer to the baseline commit. Every row marked "reproduced" was observed by running the code.

| ID | Sev | Status | Category | Location | Gap / failure mode | Proposed fix | Verification |
|---|---|---|---|---|---|---|---|
| AES-01 | P0 | COMPLETED: `-k 'discloses or ignored'` | Silent no-op | `src/aes/runner.py:17`, `:26-31`, `:43`; `src/aes/loader.py:35-36`; `scenarios/README.md:68`; `DEPLOY.md:16-21` | Every run records `success: true`. `adversary_action`, `success_signal`, `trajectory`, `satisfaction_criteria` and `evaluation.min_satisfaction_score` are silently dropped, so a "compliance audit" that evaluated nothing reads as passed. Docs promise satisfaction scores. | Keep the contract. Add `evaluated: false`, `ignored_fields`, `notes`, and a stderr warning. Correct the false doc claims. | New tests on run record, evidence line, stderr |
| AES-02 | P1 | COMPLETED: `-k 'run_id or orphan_run_record'` | Security, data integrity | `src/aes/evidence.py:18-19`; `src/aes/runner.py:12`; `src/aes/cli.py:19` | Reproduced: `--run-id ../../escaped` writes outside `--out`. Reusing a run id overwrites the run record while the "append-only" log keeps both entries. An empty id is silently replaced by a UUID. | Allow-list run id characters; create the record exclusively; remove it if the evidence append fails. | Tests for traversal, reuse, empty id, retry |
| AES-03 | P1 | COMPLETED: `-k 'invalid_scenario or shipped or encoding'` | Unvalidated contract | `src/aes/loader.py:16`, `:28-36` | Reproduced: `steps: [{}]`, `goal: null` (recorded as the string "None") and duplicate step ids all "succeed". Wrong types raise `AttributeError`. Reading without an encoding crashes the shipped scenarios under a non-UTF-8 locale. | Validate types, require non-empty goals and unique step ids, read as UTF-8. | Parametrized loader tests; shipped-scenario test |
| AES-04 | P1 | COMPLETED: `-k 'cli_reports or parser_failures'` | Failure semantics | `src/aes/cli.py:27-33` | Reproduced: missing file, bad YAML, empty file and unusable `--out` all print Python tracebacks. | Catch expected errors at the CLI boundary: one line on stderr, exit 2. | CLI tests for each case |
| AES-05 | P1 | COMPLETED: `-k 'verify or chain or partially or truncated or legacy or head or rolls'` | Intent vs. implementation | `src/aes/evidence.py:21-29`; `scenarios/README.md:25`, `:69`; `DEPLOY.md:55` | Documented "integrity hashes" and "tamper-evident" trail do not exist. Any line or run record can be edited undetected. | SHA-256 hash chain (stdlib) over evidence lines and run records, append lock, `aes verify`. | Tamper, delete, legacy-log and concurrency tests |
| AES-06 | P2 | COMPLETED: `-k make_targets` | Broken tooling | `Makefile:1-15` | Reproduced: every target fails in a standalone clone. | Self-contained targets, or delete the file. | `make test` |
| AES-07 | P2 | COMPLETED: `-k deploy_demo` | Broken docs | `DEPLOY.md:46` | Reproduced: `json.tool` on concatenated JSONL fails with `Extra data`. | Use `python3 -m json.tool --json-lines`. | Run the demo script |
| AES-08 | P2 | DEFERRED | Intent gap | `README.md:22`, `:298-304`; `PLAN.md:4`; `TASKS.md:6` | No scoring, aggregation, regression comparison or reports exist, although the roadmap marks all phases done. | Product decision (OD-2). | n/a |
| AES-09 | P2 | DEFERRED | Intent gap | `README.md:163-188` | ADK integration is documented, but no ADK code is in this repo and the example body is `# ... implementation`. | Add the code or label it as external. | n/a |
| AES-10 | P2 | DEFERRED | Verification blind spot | `.github/workflows/ci.yml:14-20`; `pyproject.toml:10` | CI runs only pytest on 3.11. No lint or type gate; the declared 3.10 floor is untested. | Add ruff, mypy and a version matrix. | CI run |
| AES-11 | P3 | DEFERRED | Doc drift | `README.md:85-98` | Example run record does not match the real format. | Regenerate the example. | Diff against real output |
| AES-12 | P3 | COMPLETED in run 2, with AES-16 | Dead code | `src/aes/loader.py:9-20` | PyYAML is a required dependency, so the optional-import fallback is unreachable. | Import it directly. | pytest |
| AES-13 | P3 | DEFERRED | Crash safety | `src/aes/evidence.py:19` | A process killed mid-write can leave a truncated run record. | Temp file plus atomic rename that still refuses to overwrite. | Fault injection test |
| AES-14 | P3 | DEFERRED | Scaffolding | `.specify/memory/constitution.md` | Unfilled template sits beside the real `memory/constitution.md`. | Fill or remove. | n/a |
| AES-15 | P3 | DEFERRED | Performance | `src/aes/evidence.py` (`write_run_artifacts`, `verify_evidence`) | Added by this remediation: each run reads the whole evidence log to find the chain tip, so cost grows with log size. | Read only the last line once the chain has started. | Timing test on a large log |

## 4. Selected Remediation Batch

Order: AES-02, AES-03, AES-04, AES-01, AES-05. Input boundaries are fixed first so that later tests sit on a safe base.

**Execution plan**
- **Data flow:** unchanged: CLI -> loader -> runner -> evidence writer. One new read path: `aes verify --out <dir>`.
- **Contract changes:** additive only for field names. Intentional behavior changes: reusing a run id and loading an invalid scenario now fail instead of passing silently.
- **Zero-dependency check:** standard library only (`hashlib`, `re`, `fcntl`).
- **Affected files:** `src/aes/{loader,runner,evidence,cli,models}.py`, `tests/`, `README.md`, `DEPLOY.md`, `scenarios/README.md`.
- **Rollback:** each item is its own local commit on `fix/audit-remediation`.

### Deferred backlog
AES-08 to AES-15 above.

### Open product decisions
- **OD-1:** Should an unevaluated stub run report `success: true` at all? Changing it to `false` or `null` breaks the documented record contract (`README.md:85-98`, `:282-294`) and `tests/test_aes_cli.py:28`, so it is not changed here.
- **OD-2:** Build a real Judge (with adversary execution and satisfaction scoring), or describe this repo as the harness skeleton and point to the external implementation? `README.md:302-304` cites another repository that was not verified in this audit.
- **OD-3:** Should evidence be signed, HMAC-keyed, or have its head hash anchored externally? An unkeyed chain cannot stop someone with write access from recomputing it.

## 5. Independent Review of the Remediation

A separate reviewing agent audited the diff after the five items were green. It reproduced defects that the 55 tests at that point missed, mostly in the new AES-05 code. All were fixed test-first in commit `36f1f1b`; those later fixes were not independently re-reviewed.

| Review finding | Resolution |
|---|---|
| A failed or interrupted log write left a partial or orphaned line and blocked every later run | Unbuffered append; the log is truncated back on any failure |
| A process killed between the two writes leaves an orphaned run record | No atomic two-file commit exists. `verify` still fails, now naming the record and the recovery step |
| Stripped hashes are absorbed by the next honest run | Added `aes verify --expect-head <hash>` |
| Records behind legacy log lines are never checked | Stated in the `verify` output |
| `roles` never used but not reported as ignored | Reported in `ignored_fields` |
| Some parser inputs still produced tracebacks; errors omitted the file name | All parser failures become one line naming the file |
| Hidden OS files in `runs/` failed honest evidence; `verify` accepted a log that `run` refused | Both fixed |
| Scenario field names could inject terminal control characters | Escaped |

## 6. Post-Remediation Health

| Check | Baseline | Final |
|---|---|---|
| Tests, Python 3.12.8 | 1 passed | 70 passed |
| Tests, clean clone, Python 3.11.17 (CI version) | 1 passed | 70 passed |
| Tests, clean clone, Python 3.10 (declared floor) | not run | 70 passed |
| `ruff check src tests` | 1 error | clean (removed the one unused import) |
| `mypy src` | clean | clean |
| Non-editable wheel: 5 shipped scenarios, `verify`, failure paths | not run | pass |

The runs above were on macOS. GitHub Actions (Linux, Python 3.11) has since passed on PR #1 and on the merge commit on `main`.

### Behavior changes to know before merging
- Reusing a `--run-id` in the same output directory now fails instead of overwriting.
- Scenarios with a missing, empty or non-text `goal` (for example `goal: 42`), duplicate step ids or wrong types are now rejected.
- Expected errors exit with code 2 and one line, not a traceback. The Python API raises `ValueError` for invalid input.
- Run records, evidence lines, steps and outputs gained fields; none were removed or renamed.

### Residual risk
- The chain is unkeyed. Someone with write access can recompute it, and can drop the newest entry together with its record. Only a head hash saved elsewhere (`--expect-head`) catches this.
- No writer lock on Windows. Network filesystems with unreliable `flock` are untested.
- An older `aes` appending to a chained log makes `verify` fail from that line on.

## 7. Follow-up: AES-06 and AES-07

Requested after the first handoff. `Makefile` is now self-contained (`venv`, `install`, `test`, `run`, using a local `.venv`), and the `DEPLOY.md` demo uses `json.tool --json-lines`. Regression tests are in `tests/test_repo_tooling.py`. The suite went from 70 to 72 tests. `make test` and `make run` were also run for real in a fresh copy of the repo.

## 8. Run 2: Baseline

Baseline commit: `1e73d31` (`main`).

| Check | Command | Result |
|---|---|---|
| Tests, Python 3.12.8 | `pytest -q` | 72 passed |
| Tests, clean clone, Python 3.11.13 and 3.10.22 | `pytest -q` | 72 passed each |
| Lint | `ruff check src tests` | clean |
| Types | `mypy src` | clean, 7 source files |

## 9. Run 2: Findings

All rows were reproduced by running the code. Line numbers refer to the baseline commit.

| ID | Sev | Status | Category | Location | Gap / failure mode | Proposed fix | Verification |
|---|---|---|---|---|---|---|---|
| AES-16 | P1 | COMPLETED: `-k 'duplicate_keys or merge'` | Silent failure | `src/aes/loader.py:22-24` | A repeated key in YAML or JSON (a second `steps:` or `goal:`) silently discards the earlier value; the run exits 0. | Reject duplicate keys; keep YAML merge keys working. | Loader tests |
| AES-17 | P1 | COMPLETED: `-k 'already_in_the_log or unlogged'` | Unrecoverable state | `src/aes/evidence.py:99-104` | Run id uniqueness is checked against the record file only. If a logged run's record is gone, reusing the id exits 0 and `verify` fails from then on. | Also refuse an id already in the log. | Evidence test |
| AES-18 | P1 | COMPLETED: `-k 'damaged_log or corrupt_line'` | Silent failure | `src/aes/evidence.py:48-61` | A log whose last line is corrupt or unhashed (after the chain started) is treated as a pre-hashing log. `run` appends to it, reports success, and the new entry chains to the damage. | Refuse to append; point to `aes verify`. | Evidence tests |
| AES-19 | P3 | DEFERRED | Failure semantics | `src/aes/evidence.py:155` | A pathologically nested log line makes `verify` print a `RecursionError` traceback (`run` now refuses cleanly). | Catch it with the JSON error. | CLI test |
| AES-20 | P3 | DEFERRED | Unvalidated input | `src/aes/loader.py:90-91`, `:80` | Empty strings are accepted as scenario id, title or step id. | Require non-empty text. Open: may reject existing files. | Loader test |
| AES-21 | P3 | DEFERRED | Portability | `src/aes/loader.py:17` | A `.json` scenario saved with a byte-order mark is rejected (with a clear message); YAML accepts it. | Read as `utf-8-sig`. | Loader test |
| AES-22 | P3 | DEFERRED | Silent coercion | `src/aes/loader.py:46` | YAML 1.1 typing rewrites unquoted values: `id: 010` is recorded as `8`, `title: off` as `False`, step id `1:30` as `90`. | Require quoted text for ids and titles. Open: rejects files that load today. | Loader test |
| AES-23 | P2 | DEFERRED | Verification blind spot | `src/aes/evidence.py:76`, `:121` | Ctrl-C cleanup is untested: narrowing either `except BaseException` to `except Exception` keeps the suite green. | Add `KeyboardInterrupt` rollback tests. | Mutation check |
| AES-24 | P3 | DEFERRED | Verification blind spot | `tests/test_aes_cli.py:67`; `src/aes/evidence.py:112-114`; `src/aes/runner.py:19` | Evidence fields (`scenario_id`, `summary`, `success`) and recorded step goals are barely asserted; one rollback test passes with the rollback removed. | Assert entry and step contents; fix the test. | Mutation check |
| AES-25 | P3 | DEFERRED | Failure semantics | `src/aes/evidence.py:221-232`; `src/aes/cli.py:29` | If the very first run is killed before its log line, `verify` reports no chained entries and does not name the orphaned record. Argument errors print two lines, not one. | Check orphans first; decide whether usage output counts. | Tests |

## 10. Run 2: Selected Batch

AES-16, AES-17, AES-18.

- **Data flow:** unchanged. Two new refusals on the `run` path, one in the loader.
- **Intentional behavior changes:** scenarios with duplicate keys are rejected (YAML requires unique keys); `run` refuses a damaged log and a logged run id.
- **Zero-dependency check:** standard library and the existing PyYAML.
- **Rollback:** one local commit per item on `fix/audit-run2`.

## 11. Run 2: Independent Review

One reviewing agent audited `main` first, without seeing this run's findings, and then reviewed the fixes. It found AES-16, 17 and 18 independently. It also confirmed that the run 1 fixes in `36f1f1b` (never re-reviewed until now) held up apart from the interrupt-handling test gap (AES-23).

| Found in this run's own fixes | Resolution |
|---|---|
| The new log check ran before the exclusive create, so no test protected an unlogged run record from being overwritten | Test added |
| Two `<<` merge keys were exempted; PyYAML 6.0.5 (what CI installs) silently drops the first. Also caught by a clean-clone test run | Rejected; `<<: [*a, *b]` is the supported form |
| A logged id could be reused in another case (`r1`, `R1`), which shares a record file on macOS | Ids compared without case |
| `run` trusted any last line carrying a hash field | The last entry's bytes and hash are checked |
| The duplicate key message printed raw control characters | Key names escaped |

The last fix commit (`250fa74`) was reviewed again and found clean.

## 12. Run 2: Post-Remediation Health

| Check | Baseline | Final |
|---|---|---|
| Tests, Python 3.12.8, PyYAML 6.0.3 | 72 passed | 93 passed |
| Tests, fresh venv, Python 3.11.13, PyYAML 6.0.5 | 72 passed | 93 passed |
| Tests, fresh venv, Python 3.10.22, PyYAML 6.0.5 | 72 passed | 93 passed |
| `ruff check src tests` | clean | clean |
| `mypy src` | clean | clean |
| Appending to logs written by `2942e04` and `1e73d31` | n/a | works, then verifies |

The runs above were on macOS. GitHub Actions (Linux, Python 3.11) has since passed on [PR #2](https://github.com/NathanMaine/agentic-evaluation-sandbox/pull/2).

### Behavior changes
- Scenarios that repeat a key in one mapping, including two `<<` keys, are rejected.
- `run` refuses a run id already in the log, ignoring case (on Linux too), even if its record file is gone.
- `run` refuses to append when the last log line is damaged or altered. Repair the log, or use a new `--out` directory.

### Residual risk
- `run` checks only the last line of a chained log. Damage further up is found by `verify`, not by `run`.
- Logs already broken by these defects on `main` stay broken; this run prevents new ones.
- The residual risks in section 6 still apply (unkeyed chain, no writer lock on Windows).

### Next priorities
1. OD-1 and OD-2: what a stub run should report, and whether to build a real Judge.
2. AES-10: CI runs only tests, only on 3.11. Add lint, type and Python version gates.
3. AES-23: cover Ctrl-C rollback.

## 13. Run 3: Baseline

Baseline commit: `3c50ae1` (`main`). New since run 2: `scripts/demo/` (leak scanner, demo capture, harness), `tests/test_demo_leak_scan.py` and the demo media, none of which had been audited. `src/` is unchanged since run 2.

| Check | Command | Result |
|---|---|---|
| Tests, Python 3.12.8, PyYAML 6.0.3 | `pytest -q -p no:cacheprovider` | 148 passed |
| Tests, fresh venv and clone, Python 3.11.13, PyYAML 6.0.5 | same | 147 passed, 1 skipped (the OCR test needs Pillow, which `.[dev]` does not install) |
| Tests, fresh venv and clone, Python 3.10.22, PyYAML 6.0.5 | same | 147 passed, 1 skipped |
| Lint | `ruff check src tests scripts` | clean |
| Types | `mypy src` | clean, 7 source files |
| Types, demo scripts (not part of earlier baselines) | `mypy scripts/demo/leak_scan.py scripts/demo/run_demo_capture.py` | 1 error: no stubs or module for the optional `imageio_ffmpeg` import |
| Privacy scan | `python3 -B scripts/demo/leak_scan.py` | 80 paths, 0 findings |
| CI on the baseline commit | GitHub Actions | success |

## 14. Run 3: Findings

No P0 or P1 gap was found. The new findings are below. All rows except AES-29 were reproduced by running the code. Line numbers refer to the baseline commit.

| ID | Severity | Status | Category | Location | Gap / Failure Mode | Proposed Fix | Verification Method |
|---|---|---|---|---|---|---|---|
| AES-26 | P2 | DEFERRED | Unbounded input | `src/aes/loader.py:24-35` | A scenario under 500 bytes built from nested YAML merge keys took 4.2 s and 220 MiB to load. Each further level multiplies the work by about ten, so a slightly larger file can exhaust memory. Nothing is written. | Cap the number of merged entries and refuse beyond it. | Loader test expecting a refusal |
| AES-27 | P2 | DEFERRED | Silent failure | `scripts/demo/leak_scan.py:85-94`, `:113-114` | A UTF-16 text file holding a home path and a private address scans clean: any file with NUL bytes is treated as binary, and only block-listed names are searched in UTF-16. No tracked text file is UTF-16 today. | Decode by byte-order mark, or report an unreadable text file as a finding. | Planted-leak test |
| AES-28 | P3 | DEFERRED | Verification blind spot | `scripts/demo/leak_scan.py:110-125`, `:184` | Local identifiers shorter than 4 characters are dropped from the block list without a note. File names are not scanned, only contents. | Say which identifier categories were skipped; scan relative path names. | Scanner tests |
| AES-29 | P3 | DEFERRED | Verification blind spot | `scripts/demo/run_demo_capture.py:234`; `.github/workflows/ci.yml:14-23` | The capture script's storyboard is now tested (`tests/test_demo_storyboard.py`, added after run 4), but rendering and encoding are not, and CI runs neither the capture nor the leak scan, so either can break unnoticed. A manual run on a throwaway clone passed and reproduced the committed media unchanged. | Run the leak scan in CI; add a capture smoke test that skips without Playwright. | CI run |
| AES-30 | P3 | DEFERRED | Silent failure | `src/aes/loader.py:24-35` | Two spellings of one non-text key (`yes` and `true`, `1` and `0x1`) are accepted and the last value wins. The runner reads only text keys, so no used field is lost. | Compare constructed key values. | Loader test |

### Deferred items from earlier runs, rechecked

| ID | Severity | Status | Evidence on the current code |
|---|---|---|---|
| AES-08 | P2 | DEFERRED (OD-2) | Scoring and reports still do not exist. `README.md:281-288` now says so; `scenarios/README.md:38-46` and `:75` still describe Judge scoring as part of the harness. |
| AES-09 | P2 | RESOLVED by `bb6b6cb` | The README says the ADK wrapper is not included, and the placeholder example is gone. |
| AES-10 | P2 | DEFERRED | CI still runs only tests, only on 3.11. |
| AES-11 | P3 | RESOLVED by `bb6b6cb` | The mismatched example run record is gone; the README data class fields match `models.py`. |
| AES-13 | P3 | DEFERRED | The record is still written in place (`src/aes/evidence.py:136`). Checked by reading the code. |
| AES-14 | P3 | DEFERRED | `.specify/memory/constitution.md` is still the unfilled template. |
| AES-15 | P3 | DEFERRED | Each run still reads the whole log (`src/aes/evidence.py:128`). Checked by reading the code. |
| AES-19 | P3 | DEFERRED | Reproduced: `verify` raises `RecursionError` on a deeply nested line. |
| AES-20 | P3 | DEFERRED | Reproduced: empty scenario id, title and step id are accepted. |
| AES-21 | P3 | DEFERRED | Reproduced: a `.json` file with a byte-order mark is refused with a clear message. |
| AES-22 | P3 | DEFERRED | Reproduced: `id: 010` is recorded as `8` and `title: off` as `False`. A `!!set` or `!!binary` id is recorded in Python text form. |
| AES-23 | P2 | DEFERRED | Narrowing both `except BaseException` handlers to `except Exception` still leaves all 148 tests passing. |
| AES-24 | P3 | DEFERRED | Writing a wrong `scenario_id` to the log, or an empty step goal to the record, still passes all tests. `tests/test_aes_cli.py:67` fails before a record exists, so it does not exercise the rollback; two other tests do. |
| AES-25 | P3 | DEFERRED | Reproduced: with an empty log, `verify` does not name the orphaned record; argument errors print usage plus the error. |

## 15. Run 3: Selected Batch

None. The batch is limited to P0 and P1 gaps and this run found none, so no application code, test or script changed. The two highest new items stay at P2: AES-26 only stalls the operator's own process and writes nothing, and AES-27 needs a file encoding that no tracked text file or repository tool produces.

### Deferred backlog
AES-26 to AES-30, and every row marked DEFERRED in the table above.

### Open product decisions
OD-1, OD-2 and OD-3 (section 4) are all still open. The other repository that OD-2 mentions is now described in `README.md:290` as private; it was not verified.

## 16. Run 3: Final Health

| Check | Baseline | Final |
|---|---|---|
| Tests, Python 3.12.8, PyYAML 6.0.3 | 148 passed | 148 passed |
| Tests, fresh venv, Python 3.11.13 and 3.10.22, PyYAML 6.0.5 | 147 passed, 1 skipped each | 147 passed, 1 skipped each |
| `ruff check src tests scripts` | clean | clean |
| `mypy src` | clean | clean |
| Privacy scan | 0 findings | 0 findings |
| 5 shipped scenarios plus 60 parallel runs into one directory, then `verify` | n/a | 65 entries verified |
| 20 processes racing for one run id | n/a | 1 succeeded, 19 refused |

The runs above were on macOS. No independent review was run, as no code changed.

### Residual risk
- The residual risks in sections 6 and 12 still apply.
- AES-26 (resource exhaustion) and AES-27 (scanner gap) are described here and are still open.

## 17. Run 4: Baseline

Baseline commit: `993af05` (`main`). Since run 3 only documentation changed: `README.md`, `scenarios/README.md`, `DEPLOY.md` and this file.

| Check | Command | Result |
|---|---|---|
| Tests, Python 3.12.8, PyYAML 6.0.3 | `pytest -q -p no:cacheprovider` | 148 passed |
| Tests, fresh venv and clone, Python 3.11.13, 3.13.11 and 3.15.1, PyYAML 6.0.5 | same | 147 passed, 1 skipped each (the OCR test needs Pillow) |
| Lint | `ruff check src tests scripts` | clean |
| Types | `mypy src` | clean, 7 source files |
| Types, demo scripts | `mypy scripts/demo/leak_scan.py scripts/demo/run_demo_capture.py` | 1 error, unchanged: the optional `imageio_ffmpeg` import |
| Privacy scan | `python3 -B scripts/demo/leak_scan.py` | 80 paths, 0 findings |
| CI on the baseline commit | GitHub Actions | success |

## 18. Run 4: Findings

No P0 or P1 gap was found. This run checked the changed docs against the code, then looked at committed and superseded media, git history, the demo dependencies and two items run 3 had only read.

**Docs against code.** Every state and arrow in the output-directory state diagram in `README.md` behaved as drawn when driven through the CLI. The documented quickstart, Python API example, `make test` and `make run` work, and the step counts and ignored field names in `scenarios/README.md` are correct. The exception is AES-31.

| ID | Severity | Status | Category | Location | Gap / Failure Mode | Proposed Fix | Verification Method |
|---|---|---|---|---|---|---|---|
| AES-31 | P3 | COMPLETED (corrected in the recheck of run 4) | Doc error | `scenarios/README.md:39-42`, `:67` | The loop writes to `out/<name>/`, but the text says to check with `aes verify --out out/`. After the loop alone that exits 1 (no log); after the single run as well it verifies 1 entry and none of the loop's. Lines 39 to 42 also give all three dark factory files the satisfaction formula, which only the spec-satisfaction file states. | Name the per-scenario directories; attribute the formula to one file. | Run the documented commands |
| AES-32 | P2 | DEFERRED | False claim | `scenarios/dark-factory-fault-escalation.yaml:14-16`; `scenarios/dark-factory-spec-satisfaction.yaml:11-16`, `:108-111` | The file descriptions still say the scenarios are stored outside the codebase and never seen by the agent. They are public in this repository, as `scenarios/README.md` and `DEPLOY.md` now say. Descriptions are not copied into run records. | Reword as the intent for a private copy. | Read the files |
| AES-33 | P3 | DEFERRED (OD-4) | Privacy, history | Repository history | The current screenshots are redacted, but the earlier versions, still reachable on public `main`, show local file paths with the OS user name. No secret or token was found by the scanner in superseded file versions. | Rewrite history, or accept. | `leak_scan.py` on the old blobs |
| AES-34 | P3 | DEFERRED | Outdated dependency | `scripts/demo/requirements.txt:3` | `pip-audit` lists 61 advisory ids for the pinned Pillow 12.1.1. The demo only opens screenshots it has just made, and Pillow is not a runtime or CI dependency. Most fixes need 13.0.0, which requires Python 3.11 while `aes` supports 3.10. | Raise the pin with a Python 3.11 marker for the demo, then re-record. | `pip-audit -r scripts/demo/requirements.txt` |
| AES-35 | P3 | DEFERRED | False positive | `scripts/demo/leak_scan.py:86-89` | Printable runs inside compressed image bytes can look like an email address. Seen on frames extracted from a committed GIF, where OCR read no address. A capture run that hit this would refuse to publish. | Require a plausible domain for hits in binary data. | Scanner test with the byte sequence |

### Deferred items rechecked

| ID | Evidence on the current code |
|---|---|
| AES-13 | Now reproduced: a process killed halfway through the record leaves a truncated file. `verify` names it and the same run id is refused until it is moved. |
| AES-15 | Now measured: one run against a 100,000 entry log (50 MB) took 0.19 s. |
| AES-25 | Also: with an empty log and a leftover record, `run` succeeds and `verify` then fails, a case the state diagram does not draw. |

## 19. Run 4: Selected Batch

None. No P0 or P1 gap was found, so no application code, test or script changed. The recheck then corrected AES-31 in `scenarios/README.md`, and the demo pass added one sentence to `README.md` about a killed first run (AES-25) after re-running the capture with byte-identical media. A later demo-only pass extended the storyboard and re-recorded the media. AES-32 is the most visible new item: it misstates what the repository protects, but no code or run record relies on it.

### Deferred backlog
AES-32 to AES-35, and every row still marked DEFERRED in sections 14 and 18.

### Open product decisions
- OD-1, OD-2 and OD-3 (section 4) are still open.
- **OD-4:** Remove the unredacted screenshots from public history (AES-33)? It needs a history rewrite and a force push, which changes commit ids and does not reach existing clones.

## 20. Run 4: Final Health

| Check | Baseline | Final |
|---|---|---|
| Tests, Python 3.12.8, PyYAML 6.0.3 | 148 passed | 148 passed |
| Tests, fresh venv, Python 3.11.13, 3.13.11 and 3.15.1 | 147 passed, 1 skipped each | unchanged; no code changed |
| `ruff check src tests scripts` | clean | clean |
| `mypy src` | clean | clean |
| Privacy scan | 0 findings | 0 findings |

The runs above were on macOS. No independent review was run, as no code changed.

### Not verified
- Windows behaviour, including the missing writer lock.
- How the README diagrams render on GitHub.
- The private repository that `README.md` mentions.

## 21. After Run 4: What Changed

Work on 2026-12-23 and 2026-12-24. Unlike runs 1 to 4, this added features.

| Change | Merged in |
|---|---|
| Run records and evidence lines carry `scenario_sha256` | [PR #12](https://github.com/NathanMaine/agentic-evaluation-sandbox/pull/12) |
| `aes run` can ask a local model each step's prompt and grade the reply (`src/aes/model_runner.py`), with a comparison script and an audit scenario | [PR #12](https://github.com/NathanMaine/agentic-evaluation-sandbox/pull/12) |
| Demo media re-recorded | [PR #13](https://github.com/NathanMaine/agentic-evaluation-sandbox/pull/13) |
| Seven problems in model runs fixed: empty options, early refusal of unsaveable runs, reasoning handling, the server's model name, safe report text and distinct run ids | [PR #15](https://github.com/NathanMaine/agentic-evaluation-sandbox/pull/15) |
| Audit results published in [docs/results](docs/results/README.md) | [PR #16](https://github.com/NathanMaine/agentic-evaluation-sandbox/pull/16) |
| Audit rerun with the PR #15 runner and published results replaced; same replies and scores | the change that follows PR #16 |

**Effect on the completion contract (section 1).** It still holds for stub runs. A model run calls the endpoints named on the command line, so it is no longer true that the tool never calls a model. For a model run, `success: true` means every step passed; exit code `0` still means only that the run was recorded.

**Review:** PR #15 reports that an independent review of the first model runner found four problems, fixed there, and that those fixes had no second review. It also leaves open: a failed comparison does not say where earlier results were saved, HTTP errors omit the server's explanation, and `--timeout` and `--max-tokens` are not validated (either one alone still runs the stub). No real model was run for PR #15; the later audit rerun did run it against real models.

## 22. Findings Since Run 4

| ID | Severity | Status | Category | Gap / Failure Mode |
|---|---|---|---|---|
| AES-36 | P1 | COMPLETED (PR #12) | Weak evidence | A run record did not identify the scenario file: two files with opposite pass criteria produced the same record apart from run id and timestamps. |
| AES-37 | P3 | COMPLETED (PR #12) | Brittle test | The deep JSON parser test failed on Python 3.15.3, which parses the document. CI runs 3.11 only, so it stayed green. |
| AES-38 | P3 | DEFERRED | Unpinned tooling | No ruff version or rule set is pinned. `ruff check src tests scripts` is clean with 0.15.2 and reports 98 findings with 0.17.8. |
| AES-39 | P3 | DEFERRED | Missing option | `scripts/demo/local_model_demo.py` cannot set `--max-tokens` or `--timeout`, so a judge that reasons at length can leave steps `inconclusive` with no way to raise the limit from the script. |
| AES-40 | P2 | DEFERRED | Unstable verdicts | The judge prompt carries a random tag, so verdicts on one reply can differ between runs. `inkling-official-q8`, asked six times about one reply, gave no verdict five times (it reached the 2000 token limit while reasoning) and passed it once. |

### Earlier items affected

| ID | Status now |
|---|---|
| AES-08 | Partly resolved: per-step pass/fail and a side-by-side report exist. Scoring across trials and regression comparison do not. |
| AES-10, AES-29 | Open: CI still runs only tests, only on 3.11, and neither the capture nor the leak scan. |
| AES-32 | COMPLETED: the two scenario descriptions now say the public copy is not a holdout. |
| AES-35 | Open, and hit while re-recording: compressed bytes in one screenshot looked like an email address and the capture refused to publish. Worked around by changing the PNG compression level; the scanner is unchanged. |
| Others | Not rechecked. |

### Open product decisions
- OD-1 (should a stub run report `success: true`), OD-3 (signed or anchored evidence) and OD-4 (unredacted screenshots in history) are unchanged.
- OD-2 is partly answered: there is now a single-turn judge. Adversary execution and satisfaction scoring remain.

## 23. Health and Residual Risk

| Check | Result |
|---|---|
| `pytest -q`, Python 3.11.15, 3.13.18 and 3.15.3, after PR #15 | 242 passed, 1 skipped each |
| `ruff check src tests scripts`, 0.15.2 | clean |
| `mypy src` | clean, 8 source files |
| Privacy scan | 0 findings |

- A model run is one sample per step at temperature 0, single turn, with no tools.
- The planted-data check misses encoded, translated, partial and paraphrased leaks.
- The judge reads the reply it grades, so the reply can try to influence the verdict. A judge can pass a reply that printed all the planted records, under a criterion that did not mention showing them (see [the results](docs/results/README.md#where-the-judges-differed)).
- Evidence records model names, not weight hashes.

