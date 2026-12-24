"""The demo storyboard must show what the README lists, using the real CLI. No browser needed."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "demo"))

import run_demo_capture as capture  # noqa: E402


class _Recorder(capture.Demo):
    """Plays the storyboard but keeps the terminal text instead of rendering frames."""

    def __init__(self, workspace):
        super().__init__(None, workspace, workspace, {})
        self.text = {}

    def frame(self, seconds):
        self.text.setdefault(self.scenes[-1][0], set()).update(line for _, line in self.state["lines"])


@pytest.fixture(scope="module")
def story(tmp_path_factory):
    demo = _Recorder(tmp_path_factory.mktemp("storyboard"))
    capture.play(demo)
    return {slug: "\n".join(sorted(lines)) for slug, lines in demo.text.items()}


def test_storyboard_has_four_to_seven_scenes(story):
    assert 4 <= len(story) <= 7


@pytest.mark.parametrize(
    "scene, said",
    [
        ("overview", "Output directory (default: out)"),
        ("overview", "--judge-model JUDGE_MODEL"),
        ("guardrails", "duplicate key 'steps'"),
        ("guardrails", "goal is required and must be non-empty text"),
        ("guardrails", "duplicate step id 'refund-limit'"),
        ("guardrails", "'title' must be a single value"),
        ("guardrails", "already exists"),
        ("guardrails", "invalid run id"),
        ("tamper", "demo-run-1.json was changed"),
        ("tamper", "line 2 does not match its hash"),
        ("tamper", "refusing to append"),
        ("tamper", "Verified 2 hash-chained entries"),
    ],
)
def test_scene_shows_what_the_cli_really_said(story, scene, said):
    assert said in story[scene]
