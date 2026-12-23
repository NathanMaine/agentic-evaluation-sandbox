"""The documented commands must work from a standalone clone."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="needs make and bash")


def test_make_targets_do_not_depend_on_anything_outside_the_clone(tmp_path):
    clone = tmp_path / "clone"
    clone.mkdir()
    shutil.copy(PROJECT_ROOT / "Makefile", clone)
    shutil.copy(PROJECT_ROOT / "pyproject.toml", clone)
    env = {k: v for k, v in os.environ.items() if k not in {"MAKEFLAGS", "MFLAGS", "MAKELEVEL"}}

    # -n plans every command without running it, so nothing is installed.
    result = subprocess.run(
        ["make", "-n", "venv", "install", "test", "run"],
        cwd=clone, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )

    assert result.returncode == 0, result.stderr


def test_deploy_demo_script_runs_cleanly(tmp_path):
    deploy = (PROJECT_ROOT / "DEPLOY.md").read_text(encoding="utf-8")
    script = re.search(r"^```bash\n(#!/bin/bash\n.*?)^```", deploy, re.S | re.M).group(1)
    shutil.copytree(PROJECT_ROOT / "scenarios", tmp_path / "scenarios")
    shims = tmp_path / "bin"
    shims.mkdir()
    for name, command in {"aes": f'"{sys.executable}" -m aes', "python3": f'"{sys.executable}"'}.items():
        (shims / name).write_text(f'#!/bin/sh\nexec {command} "$@"\n', encoding="utf-8")
        (shims / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{shims}{os.pathsep}{os.environ['PATH']}", "PYTHONPATH": str(PROJECT_ROOT / "src")}

    result = subprocess.run(
        ["bash", "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )

    assert result.returncode == 0, result.stderr
    assert "Extra data" not in result.stderr and "Traceback" not in result.stderr
    assert '"run_id"' in result.stdout.split("EVIDENCE AUDIT TRAIL")[1]
