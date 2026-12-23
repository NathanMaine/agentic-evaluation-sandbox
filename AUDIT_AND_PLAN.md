# Audit and Remediation Plan

Audit date: 2026-12-23. Baseline commit: `2942e04`. Remediation merged into `main` in [PR #1](https://github.com/NathanMaine/agentic-evaluation-sandbox/pull/1) (merge commit `bf0d9c3`).

Sections 1 to 7 record run 1. Run 2 starts at section 8 and uses the same completion contract (section 1).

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
