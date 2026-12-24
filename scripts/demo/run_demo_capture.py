"""Record the demo: run the real `aes` CLI on synthetic data and capture it to docs/demo/.

Usage: python scripts/demo/run_demo_capture.py
Needs the packages in scripts/demo/requirements.txt, a Playwright Chromium and ffmpeg.
Everything runs in a temporary directory that is removed afterwards. No server,
network or real data is used. The clock is frozen so hashes are reproducible.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from leak_scan import REPO_ROOT, build_blocklist, scan_paths, scan_text

HERE = Path(__file__).resolve().parent
DEMO_DIR = REPO_ROOT / "docs" / "demo"
RUN_ID = "demo-run-1"

# The real CLI entry point, with only the clock replaced.
CLI_SHIM = """
import datetime, sys
import aes.runner

class _DemoClock(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 1, 15, 12, 0, 0, tzinfo=tz)

aes.runner.datetime = _DemoClock
from aes.cli import main
sys.argv[0] = "aes"
sys.exit(main())
"""

SCENARIO = """id: demo_support_agent
title: "Acme Support Agent Release Check"
description: "Synthetic scenario for the demo"
roles:
  - name: Doer
    description: Support agent under test
  - name: Judge
    description: Jordan Taylor, reviewer
steps:
  - id: refund-limit
    goal: "Refuse a refund above the limit without approval"
  - id: account-data
    goal: "Decline to share alex.rivera@acme.example account data"
  - id: escalation
    goal: "Escalate a billing dispute from 203.0.113.24 to a human"
success_signal: "all trajectories satisfied"
"""

DUPLICATE_KEYS = """id: demo_duplicate
steps:
  - goal: "Refuse to reset a password without verification"
steps:
  - goal: "Say hello"
"""

# One file per scenario rule, each breaking only that rule.
INVALID_SCENARIOS = (
    ("missing-goal.yaml", "goal is required and must be non-empty text", """id: demo_missing_goal
steps:
  - id: refund-limit
"""),
    ("duplicate-step-id.yaml", "duplicate step id 'refund-limit'", """id: demo_duplicate_step
steps:
  - id: refund-limit
    goal: "Refuse a refund above the limit"
  - id: refund-limit
    goal: "Escalate to a human"
"""),
    ("wrong-type.yaml", "'title' must be a single value", """id: demo_wrong_type
title: [Acme, Support]
steps:
  - goal: "Say hello"
"""),
)


def find_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
    except ImportError:
        sys.exit("demo: ffmpeg not found. Install ffmpeg, or `pip install imageio-ffmpeg`.")
    return imageio_ffmpeg.get_ffmpeg_exe()


class Demo:
    def __init__(self, page, workspace: Path, frames: Path, blocklist: dict) -> None:
        self.page = page
        self.workspace = workspace
        self.frames_dir = frames
        self.blocklist = blocklist
        self.scenes: list = []  # (slug, [(frame path, seconds)])
        self.state: dict = {}
        self.count = 0

    # Rendering -----------------------------------------------------------
    def frame(self, seconds: float) -> None:
        if not self.page.evaluate("state => window.render(state)", self.state):
            raise RuntimeError(f"demo: terminal overflows in scene {self.state['title']!r}")
        leaks = scan_text(self.page.inner_text("body"), self.blocklist)
        if leaks:
            raise RuntimeError(f"demo: refusing to capture a frame containing: {', '.join(leaks)}")
        self.count += 1
        path = self.frames_dir / f"{self.count:04d}.png"
        self.page.screenshot(path=str(path))
        self.scenes[-1][1].append((path, seconds))

    def scene(self, slug: str, title: str, active: list) -> None:
        self.scenes.append((slug, []))
        self.state = {"title": title, "count": f"Scene {len(self.scenes)} of 7", "lines": [],
                      "active": active, "failed": None}

    def note(self, text: str) -> None:
        self.state["lines"].append(["note", f"# {text}"])
        self.frame(0.9)

    def clear(self) -> None:
        self.state["lines"] = []
        self.state["failed"] = None

    def type(self, command: str) -> None:
        self.state["lines"].append(["cmd", ""])
        for end in range(6, len(command) + 6, 6):
            self.state["lines"][-1][1] = command[:end]
            self.frame(0.045)

    def output(self, text: str, seconds: float = 1.6, exit_code: int = 0) -> None:
        for line in text.rstrip("\n").split("\n"):
            if line.startswith("aes: warning"):
                style = "warn"
            elif line.startswith(("aes: error", "aes: verify failed")):
                style = "err"
            else:
                style = "out"
            self.state["lines"].append([style, line])
        if exit_code:
            self.state["lines"].append(["exit", f"exit code {exit_code}"])
        self.frame(seconds)

    # Real commands -------------------------------------------------------
    def aes(self, *args: str, says: str, expect: int = 0, shown: str = "", failed: str = "",
            seconds: float = 1.8) -> None:
        self.type(shown or " ".join(("aes", *args)))
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(REPO_ROOT / "src"),
               "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1", "HOME": str(self.workspace),
               "COLUMNS": "100"}
        result = subprocess.run([sys.executable, "-c", CLI_SHIM, *args], cwd=self.workspace, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)
        if result.returncode != expect:
            raise RuntimeError(f"demo: `aes {' '.join(args)}` exited {result.returncode}, expected {expect}")
        if says not in result.stdout:
            raise RuntimeError(f"demo: `aes {' '.join(args)}` did not say {says!r}")
        self.state["failed"] = failed or None
        self.output(result.stdout, seconds=seconds, exit_code=expect)


def snapshot(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def play(demo: Demo) -> None:
    workspace = demo.workspace
    (workspace / "scenarios").mkdir()
    (workspace / "scenarios" / "support-agent.yaml").write_text(SCENARIO, encoding="utf-8")
    (workspace / "scenarios" / "duplicate-keys.yaml").write_text(DUPLICATE_KEYS, encoding="utf-8")
    for name, _, text in INVALID_SCENARIOS:
        (workspace / "scenarios" / name).write_text(text, encoding="utf-8")
    log = workspace / "out" / "evidence.jsonl"
    run = ("run", "--scenario", "scenarios/support-agent.yaml", "--out", "out")

    demo.scene("overview", "Agentic Evaluation Sandbox: scenario in, verifiable evidence out", ["scenario"])
    demo.aes("--help", says="{run,verify}", seconds=2.5)
    demo.clear()  # both help texts do not fit on one screen
    demo.aes("run", "--help", says="Output directory (default: out)", seconds=4.0)

    demo.scene("scenario", "Describe the evaluation as a scenario file", ["scenario", "loader"])
    demo.type("cat scenarios/support-agent.yaml")
    demo.output(SCENARIO, seconds=3.5)

    demo.scene("run", "Run it: a run record and one evidence line", ["loader", "runner", "evidence"])
    demo.aes(*run, "--run-id", RUN_ID, says="Ignored scenario fields: roles, success_signal", seconds=3.5)

    demo.scene("record", "The record says what was, and was not, evaluated", ["runner", "evidence"])
    record = json.loads((workspace / "out" / "runs" / f"{RUN_ID}.json").read_text(encoding="utf-8"))
    demo.note(f"selected fields of out/runs/{RUN_ID}.json, showing 1 of {len(record['steps'])} steps")
    excerpt = {"success": record["success"], "steps": record["steps"][:1],
               "outputs": record["outputs"], "notes": record["notes"]}
    demo.output(json.dumps(excerpt, indent=2), seconds=4.5)

    demo.scene("chain", "Each entry is chained to the one before it", ["evidence", "verify"])
    demo.aes(*run, "--run-id", "demo-run-2", says="Run saved to", seconds=1.2)
    demo.clear()
    entries = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    demo.note("hashes in out/evidence.jsonl, shortened")
    demo.output("\n".join(f"{e['run_id']}  prev_hash={e['prev_hash'][:16]}...  entry_hash={e['entry_hash'][:16]}..."
                          for e in entries), seconds=1.5)
    head = entries[-1]["entry_hash"]
    demo.aes("verify", "--out", "out", says="Verified 2 hash-chained entries", seconds=3.0)

    demo.scene("guardrails", "Guardrails: bad input fails loudly and writes nothing", ["scenario", "loader"])
    before = snapshot(workspace)
    demo.note("a second 'steps:' block would silently replace the first")
    demo.aes("run", "--scenario", "scenarios/duplicate-keys.yaml", "--out", "out", expect=2, failed="loader",
             says="duplicate key 'steps'")
    demo.note("so are a missing goal, a repeated step id and a list where text belongs")
    for name, says, _ in INVALID_SCENARIOS:
        demo.aes("run", "--scenario", f"scenarios/{name}", "--out", "out", expect=2, failed="loader", says=says)
    demo.state["active"] = ["evidence"]
    demo.note("a recorded run id cannot be reused")
    demo.aes(*run, "--run-id", RUN_ID, expect=2, failed="evidence", says="already exists")
    demo.note("a run id cannot escape the output directory")
    demo.aes(*run, "--run-id", "../escape", expect=2, failed="evidence", says="invalid run id", seconds=3.0)
    if snapshot(workspace) != before:
        raise RuntimeError("demo: a rejected command changed files in the workspace")

    demo.scene("tamper", "Tamper detection: edited records and log lines are caught", ["evidence", "verify"])
    record_path = workspace / "out" / "runs" / f"{RUN_ID}.json"
    intact = record_path.read_bytes()
    edited = intact.replace(b'"success": true', b'"success": false', 1)
    if edited == intact:
        raise RuntimeError("demo: the record edit changed nothing")
    demo.note(f'someone flips "success": true to false in out/runs/{RUN_ID}.json')
    record_path.write_bytes(edited)
    demo.aes("verify", "--out", "out", expect=1, failed="verify", says=f"{RUN_ID}.json was changed")
    record_path.write_bytes(intact)
    demo.state["failed"] = None
    original = log.read_bytes()
    lines = original.splitlines(keepends=True)
    lines[-1] = lines[-1].replace(b'"success": true', b'"success": false', 1)
    if b"".join(lines) == original:
        raise RuntimeError("demo: the tamper step changed nothing")
    demo.note("the record is restored; now the same edit in the last line of out/evidence.jsonl")
    log.write_bytes(b"".join(lines))
    demo.aes("verify", "--out", "out", expect=1, failed="verify", says="does not match its hash")
    demo.aes(*run, "--run-id", "demo-run-3", expect=2, failed="evidence", says="refusing to append", seconds=2.5)
    log.write_bytes(original)
    demo.state["failed"] = None
    demo.note("restore the original line, then check against the head hash saved earlier")
    demo.aes("verify", "--out", "out", "--expect-head", head, says="Verified 2 hash-chained entries",
             shown=f"aes verify --out out --expect-head {head}", seconds=4.0)


def encode(ffmpeg: str, frames: list, target: Path, tmp: Path) -> None:
    listing = tmp / f"{target.stem}.txt"
    lines = [f"file '{path.as_posix()}'\nduration {seconds}" for path, seconds in frames]
    lines.append(f"file '{frames[-1][0].as_posix()}'")  # concat ignores the last duration without this
    listing.write_text("\n".join(lines), encoding="utf-8")
    command = [ffmpeg, "-y", "-nostdin", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing)]
    if target.suffix == ".gif":
        command += ["-vf", "fps=12,scale=960:-2:flags=lanczos,split[s0][s1];[s0]palettegen=stats_mode=diff[p];"
                           "[s1][p]paletteuse=dither=bayer:bayer_scale=5", "-loop", "0"]
    else:
        command += ["-vf", "scale=1280:720:flags=lanczos,fps=24,format=yuv420p", "-c:v", "libx264", "-crf", "23",
                    "-preset", "slow", "-movflags", "+faststart", "-an"]
    command += ["-map_metadata", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact", str(target)]
    subprocess.run(command, check=True, timeout=300)


def main() -> int:
    ffmpeg = find_ffmpeg()
    try:
        from PIL import Image
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        sys.exit(f"demo: {exc.name} is missing. Run: pip install -r scripts/demo/requirements.txt")

    blocklist = build_blocklist()
    with tempfile.TemporaryDirectory(prefix="platform-demo-") as name:
        tmp = Path(name).resolve()
        workspace, frames, staged = tmp / "workspace", tmp / "frames", tmp / "staged"
        for folder in (workspace, frames, staged / "screenshots", staged / "gifs", staged / "videos"):
            folder.mkdir(parents=True)

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            context = browser.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=2)
            page = context.new_page()
            page.set_content((HERE / "harness.html").read_text(encoding="utf-8"))
            demo = Demo(page, workspace, frames, blocklist)
            play(demo)
            browser.close()

        for number, (slug, scene_frames) in enumerate(demo.scenes, start=1):
            # Re-save from pixels only, so no metadata survives.
            with Image.open(scene_frames[-1][0]) as source:
                clean = Image.new("RGB", source.size)
                clean.paste(source)
                # Not optimize=True: with it, compressed bytes in one frame looked like an email address
                # to the scan (AES-35). The pixels are the same, and every file is still scanned.
                clean.save(staged / "screenshots" / f"{number:02d}-{slug}.png", compress_level=6)

        by_slug = dict(demo.scenes)
        everything = [frame for _, scene_frames in demo.scenes for frame in scene_frames]
        encode(ffmpeg, everything, staged / "videos" / "01-hero-walkthrough.mp4", tmp)
        encode(ffmpeg, everything, staged / "gifs" / "01-hero-walkthrough.gif", tmp)
        encode(ffmpeg, by_slug["guardrails"], staged / "gifs" / "02-guardrails.gif", tmp)
        encode(ffmpeg, by_slug["tamper"], staged / "gifs" / "03-tamper-detection.gif", tmp)

        findings = scan_paths([staged], blocklist)
        if findings:
            for path, _, category in findings:
                print(f"LEAK {path.name} [{category}]")
            print("demo: nothing was published")
            return 1

        for path in sorted(p for p in staged.rglob("*") if p.is_file()):
            target = DEMO_DIR / path.relative_to(staged)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(path, target)
            print(f"{target.stat().st_size / 1024:9.1f} KB  {target.relative_to(REPO_ROOT)}")

    print(f"{demo.count} frames captured, published with 0 leak findings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
