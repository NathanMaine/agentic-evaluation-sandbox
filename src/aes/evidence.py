"""Run records plus a hash-chained, append-only evidence log.

Each evidence entry carries the SHA-256 of its run record, the hash of the
previous entry and its own hash. The chain is unkeyed: it exposes accidental or
partial edits, but anyone able to rewrite the whole log can recompute it. Keep
the head hash somewhere else if that matters.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, BinaryIO, Dict, Iterable

from .models import RunRecord

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows has no fcntl
    fcntl = None  # type: ignore[assignment]

# The run id becomes a filename, so it must not be able to leave the runs directory.
_RUN_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


def validate_run_id(run_id: str) -> None:
    if not _RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError(
            f"invalid run id {run_id!r}: use 1-128 letters, digits, '.', '_' or '-', "
            "starting with a letter or digit"
        )


_GENESIS = "0" * 64


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _entry_hash(body: Dict[str, Any]) -> str:
    return _sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def _is_intact(line: bytes, entry: Dict[str, Any]) -> bool:
    """True if a hashed entry is byte for byte what was written and matches its own hash."""
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    # The byte comparison rejects edits a JSON parser would hide, such as duplicate keys.
    return line == json.dumps(entry).encode("utf-8") and _entry_hash(body) == entry["entry_hash"]


def _parse(line: bytes) -> Any:
    """Return the parsed log line, or None if it cannot be parsed."""
    try:
        return json.loads(line)
    except (ValueError, RecursionError):
        return None


def _is_logged(existing: bytes, run_id: str) -> bool:
    # Ignore case: on a case-insensitive filesystem "r1" and "R1" share one record file.
    wanted = run_id.casefold()
    needle = json.dumps(run_id).encode("utf-8").lower()  # cheap filter before parsing
    for line in existing.splitlines():
        if needle in line.lower():
            entry = _parse(line)
            if isinstance(entry, dict) and str(entry.get("run_id")).casefold() == wanted:
                return True
    return False


def _chain_tip(existing: bytes, evidence_path: Path) -> str:
    """Return the prev_hash for the next entry appended after `existing`."""
    if not existing:
        return _GENESIS
    if not existing.endswith(b"\n"):
        raise ValueError(f"{evidence_path} ends with an incomplete line; refusing to append")
    lines = existing.splitlines()
    last = _parse(lines[-1])
    # Appending to a damaged log would chain new evidence onto the damage.
    if isinstance(last, dict) and "entry_hash" in last:
        if _is_intact(lines[-1], last):
            return str(last["entry_hash"])
    else:
        # Only a log written entirely before hashing existed may end without a hash.
        entries = [_parse(line) for line in lines]
        if all(isinstance(entry, dict) and "entry_hash" not in entry for entry in entries):
            return _sha256(existing)  # anchor everything that is already there
    raise ValueError(f"{evidence_path} is damaged; refusing to append. Check it with 'aes verify'")


def _lock(handle: BinaryIO, *, exclusive: bool) -> None:
    """Hold an advisory lock until the file is closed (no-op without fcntl)."""
    if fcntl is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)


def _append(log: BinaryIO, line: bytes, offset: int) -> None:
    """Append `line` with no userspace buffer; on any failure cut the log back to `offset`."""
    try:
        remaining = memoryview(line)
        while remaining:
            remaining = remaining[os.write(log.fileno(), remaining):]
    except BaseException:
        os.ftruncate(log.fileno(), offset)
        raise


def ensure_out_dirs(out_dir: Path) -> tuple[Path, Path]:
    runs_dir = out_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir, runs_dir


def check_can_write(out_dir: Path, run_ids: Iterable[str] = ()) -> None:
    """Raise now if writing these runs would fail. Creates and changes nothing.

    For callers about to do slow work; write_run_artifacts still checks for itself.
    """
    runs_dir = out_dir / "runs"
    for folder in (out_dir, runs_dir):
        nearest = next(path for path in (folder, *folder.parents) if os.path.lexists(path))
        if not nearest.is_dir() or not os.access(nearest, os.W_OK | os.X_OK):
            raise ValueError(f"cannot write to {folder}: {nearest} is not a writable directory")

    evidence_path = out_dir / "evidence.jsonl"
    existing = b""
    if evidence_path.exists():
        with evidence_path.open("a+b") as log:  # the writer's mode, so an append-only log is accepted
            _lock(log, exclusive=False)
            log.seek(0)
            existing = log.read()
    _chain_tip(existing, evidence_path)
    for run_id in run_ids:
        validate_run_id(run_id)
        if _is_logged(existing, run_id) or (runs_dir / f"{run_id}.json").exists():
            raise ValueError(f"run id {run_id!r} already exists in {out_dir}; evidence is never overwritten")


def write_run_artifacts(run: RunRecord, out_dir: Path) -> tuple[Path, Path]:
    validate_run_id(run.run_id)
    out_dir, runs_dir = ensure_out_dirs(out_dir)
    run_path = runs_dir / f"{run.run_id}.json"
    evidence_path = out_dir / "evidence.jsonl"

    with evidence_path.open("a+b") as log:
        _lock(log, exclusive=True)  # reading the tip and appending must be one step
        log.seek(0)
        existing = log.read()
        prev_hash = _chain_tip(existing, evidence_path)
        # The log, not the record file, is the history: a removed record does not free its id.
        if _is_logged(existing, run.run_id):
            raise ValueError(
                f"run id {run.run_id!r} already exists in {evidence_path}; evidence is never overwritten"
            )
        try:
            run_file = run_path.open("xb")
        except FileExistsError:
            raise ValueError(
                f"run id {run.run_id!r} already exists at {run_path}; evidence is never overwritten"
            ) from None

        try:
            record = json.dumps(run.__dict__, indent=2).encode("utf-8")
            with run_file:
                run_file.write(record)
            entry = {
                "run_id": run.run_id,
                "scenario_id": run.scenario_id,
                "scenario_sha256": run.scenario_sha256,
                "summary": run.summary,
                "success": run.success,
                "outputs": run.outputs,
                "run_record_sha256": _sha256(record),
                "prev_hash": prev_hash,
            }
            entry["entry_hash"] = _entry_hash(entry)
            _append(log, (json.dumps(entry) + "\n").encode("utf-8"), len(existing))
        except BaseException:
            # A record without its evidence line would block a retry with the same id.
            run_path.unlink(missing_ok=True)
            raise

    return run_path, evidence_path


def verify_evidence(out_dir: Path, expect_head: str | None = None) -> tuple[int, int, str]:
    """Check the log and run records; return (chained, unhashed, head_hash).

    `expect_head` is a head hash saved from an earlier verify; it must still be in
    the chain. Raises ValueError at the first sign of tampering.
    """
    evidence_path = out_dir / "evidence.jsonl"
    runs_dir = out_dir / "runs"
    if not evidence_path.is_file():
        raise ValueError(f"no evidence log at {evidence_path}")

    with evidence_path.open("rb") as log:
        _lock(log, exclusive=False)  # do not read while a writer is mid-run
        content = log.read()
        if content and not content.endswith(b"\n"):
            raise ValueError(f"{evidence_path} ends with an incomplete line")
        lines = content.splitlines(keepends=True)
        chained = unhashed = 0
        head = ""
        prefix = b""  # bytes written before the chain started
        referenced: set[str] = set()
        chain_hashes: set[str] = set()

        for number, raw in enumerate(lines, start=1):
            where = f"{evidence_path} line {number}"
            try:
                entry = json.loads(raw)
            except ValueError:
                raise ValueError(f"{where} is not valid JSON") from None
            if not isinstance(entry, dict):
                raise ValueError(f"{where} is not a JSON object")
            run_id = str(entry.get("run_id"))
            referenced.add(run_id)

            if "entry_hash" not in entry:
                if chained:
                    raise ValueError(f"{where} has no hash although the chain has started")
                unhashed += 1
                prefix += raw
                continue

            expected_prev = head if chained else (_sha256(prefix) if prefix else _GENESIS)
            if entry.get("prev_hash") != expected_prev:
                raise ValueError(f"{where} breaks the chain: an earlier line was changed, removed or reordered")
            if not _is_intact(raw.rstrip(b"\r\n"), entry):
                raise ValueError(f"{where} does not match its hash")
            validate_run_id(run_id)
            record_path = runs_dir / f"{run_id}.json"
            if not record_path.is_file():
                raise ValueError(f"{where}: run record {record_path} is missing")
            if _sha256(record_path.read_bytes()) != entry.get("run_record_sha256"):
                raise ValueError(f"{where}: run record {record_path} was changed")
            head = entry["entry_hash"]
            chain_hashes.add(head)
            chained += 1

        if not chained:
            raise ValueError(f"{evidence_path} has no hash-chained entries, so nothing can be verified")
        if expect_head is not None and expect_head not in chain_hashes:
            raise ValueError("expected head hash is not in the chain: history was rewritten or truncated")
        # Valid run ids never start with "."; such files are OS metadata, not run records.
        records = {p.stem for p in runs_dir.glob("*.json") if not p.name.startswith(".")}
        orphans = sorted(records - referenced)
        if orphans:
            raise ValueError(
                f"run records without an evidence line (interrupted run or truncated log): {', '.join(orphans)}. "
                f"Inspect them, then move them out of {runs_dir}"
            )

    return chained, unhashed, head
