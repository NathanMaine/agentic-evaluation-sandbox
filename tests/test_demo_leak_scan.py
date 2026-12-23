"""The demo's privacy gate must fail on planted leaks, or a clean result means nothing."""

import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "demo"))

import leak_scan  # noqa: E402
from leak_scan import scan_bytes, scan_paths, scan_text  # noqa: E402

# Planted values are assembled at run time so this file never contains a leak itself.
BLOCKLIST = {"zzrivera": "os user", "Jordan Q. Private": "git user.name"}
PUBLIC = ("github.com/XxZzriveraxx/",)


@pytest.mark.parametrize(
    "leak, category",
    [
        ("sk-" + "a1B2c3D4e5F6g7H8", "api key"),
        ("ghp_" + "a" * 36, "github token"),
        ("AKIA" + "ABCDEFGHIJKLMNOP", "aws key"),
        ("Bearer " + "abcdefghij0123456789", "bearer token"),
        ("eyJ" + "hbGciOiJI" + ".eyJzdWIiOiIx" + ".c2lnbmF0dXJl", "jwt"),
        ("-----BEGIN RSA " + "PRIVATE KEY-----", "private key"),
        ("192.168." + "1.20", "private ip"),
        ("10.0." + "4.93", "private ip"),
        ("172.20." + "0.1", "private ip"),
        ("someone@" + "gmail.com", "email"),
        ("/Us" + "ers/alex/project", "home path"),
        ("/ho" + "me/alex/project", "home path"),
        ("C:\\Us" + "ers\\alex", "home path"),
        ("ran by ZZRivera today", "os user"),
        ("author: Jordan Q. Private", "git user.name"),
        ("the host is 10.0." + "4.93.", "private ip"),
        ("github_" + "pat_" + "a1" * 20, "github token"),
        ("sk_" + "live_" + "a1B2c3D4e5F6g7H8", "api key"),
        ("xox" + "b-1234567890-abcdefghij", "slack token"),
        ("AI" + "za" + "a1B2c3D4" * 4 + "xyz", "google key"),
        ("hf" + "_" + "a1B2c3D4e5" * 3, "hugging face token"),
        ("AS" + "IA" + "ABCDEFGHIJKLMNOP", "aws key"),
        ("pass" + "word=hunter2hunter2", "password"),
        ("https://bob:" + "s3cretpw@host.example/x", "url credentials"),
        ("-----BEGIN PGP PRIVATE " + "KEY BLOCK-----", "private key"),
        ("authorization: bearer " + "abcdefghij0123456789", "bearer token"),
        ('{"cwd": "C:' + "\\\\Us" + 'ers\\\\alex"}', "home path"),
        ("/ro" + "ot/project", "home path"),
        ("/Vol" + "umes/Backup/x", "home path"),
    ],
)
def test_planted_leak_is_reported_by_category_without_echoing_it(leak, category):
    found = scan_text(f"before {leak} after", BLOCKLIST)

    assert category in found
    assert not any(leak in item for item in found)


@pytest.mark.parametrize(
    "harmless",
    [
        "alex@example.com and jordan@acme.example",
        "server at 203.0.113.7, bound to 127.0.0.1",
        "172.32.0.1 and 11.10.0.1 are public",
        "a risk-based, task-specific-instructions document",
        "scripts/demo/run_demo_capture.py writes out/evidence.jsonl",
    ],
)
def test_synthetic_demo_data_is_not_reported(harmless):
    assert scan_text(harmless, BLOCKLIST) == []


def test_only_the_public_repository_url_may_contain_a_blocked_name():
    url = "git clone https://github.com/XxZzriveraxx/repo.git"

    assert scan_text(url, BLOCKLIST, allowed=PUBLIC) == []
    assert "os user" in scan_text(url + " as zzrivera", BLOCKLIST, allowed=PUBLIC)


def test_leak_inside_binary_metadata_is_reported():
    png = b"\x89PNG\r\n\x1a\n\x00\x00tEXtAuthor\x00Jordan Q. Private\x00\xff\xfe"

    assert "git user.name" in scan_bytes(png, BLOCKLIST)


def test_scan_paths_names_the_file_and_line(tmp_path):
    doc = tmp_path / "doc.md"
    doc.write_text("fine\nsee /Us" + "ers/alex/x\n", encoding="utf-8")

    assert scan_paths([doc], BLOCKLIST) == [(doc, 2, "home path")]


def _png_with_text(value):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return b"\x89PNG\r\n\x1a\n" + chunk(b"zTXt", b"Comment\x00\x00" + zlib.compress(value.encode("utf-8")))


@pytest.mark.parametrize(
    "value, data",
    [
        ("abcd", b"\x00\x01abcd\x00\x01"),
        ("Zo\u00eb Privat\u00e9", "\x00Zo\u00eb Privat\u00e9\x00".encode("utf-8")),
        ("zzrivera", "zzrivera".encode("utf-16-le")),
        ("zzrivera", _png_with_text("by zzrivera")),
    ],
    ids=["short-name", "non-ascii", "utf-16", "compressed-png-text"],
)
def test_identifier_hidden_in_binary_is_reported(value, data):
    assert "os user" in scan_bytes(data, {value: "os user"})


def test_env_values_are_read_without_export_quotes_or_comments():
    text = 'export A=plainvalue # note\nB="quoted # kept"\n# C=ignored\n'

    assert leak_scan.env_values(text) == ["plainvalue", "quoted # kept"]


def test_only_this_repository_url_is_public():
    assert leak_scan.public_prefix("git" + "@github.com:Some-One/the.repo.git") == ("github.com/Some-One/the.repo",)
    assert leak_scan.public_prefix("https://github.com/Some-One/the.repo") == ("github.com/Some-One/the.repo",)


def test_scan_paths_accepts_a_directory_and_non_utf8_text(tmp_path):
    (tmp_path / "bad.md").write_bytes(b"\xff\xfe /ho" + b"me/alex/x\n")

    assert [(p.name, c) for p, _, c in scan_paths([tmp_path], BLOCKLIST)] == [("bad.md", "home path")]


def test_default_scan_covers_the_whole_repository():
    names = {p.relative_to(leak_scan.REPO_ROOT).as_posix() for p in leak_scan.default_paths()}

    assert {"README.md", "AUDIT_AND_PLAN.md", "src/aes/cli.py", "tests/test_demo_leak_scan.py"} <= names


@pytest.mark.skipif(not shutil.which("tesseract"), reason="OCR needs tesseract")
def test_path_drawn_inside_an_image_is_reported(tmp_path):
    image_module = pytest.importorskip("PIL.Image")
    from PIL import ImageDraw, ImageFont

    image = image_module.new("RGB", (900, 120), "white")
    ImageDraw.Draw(image).text((20, 40), "saved to /Us" + "ers/alex/project/out", fill="black",
                               font=ImageFont.load_default(size=28))
    image.save(tmp_path / "shot.png")

    assert "home path" in [c for _, _, c in scan_paths([tmp_path / "shot.png"], {})]


@pytest.mark.parametrize(
    "path, line, category, exempt",
    [
        ("LICENSE", "Copyright (c) 2025 Someone", "git user.name", True),
        ("scenarios/x.yaml", 'author: "Someone"', "git user.name", True),
        ("scenarios/README.md", "*Built by Someone*", "os user", True),
        ("scenarios/x.yaml", 'author: "Someone"', "private ip", False),
        ("scenarios/x.yaml", "goal: ask Someone", "git user.name", False),
        ("README.md", "Copyright (c) 2025 Someone", "git user.name", False),
    ],
)
def test_only_known_authorship_lines_may_name_the_author(path, line, category, exempt):
    assert leak_scan.is_attribution(leak_scan.REPO_ROOT / path, line, category) is exempt


def test_default_scan_includes_files_with_non_ascii_names(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "r\u00e9sum\u00e9.md").write_text("x\n", encoding="utf-8")
    monkeypatch.setattr(leak_scan, "REPO_ROOT", tmp_path)

    assert [p.name for p in leak_scan.default_paths()] == ["r\u00e9sum\u00e9.md"]


def test_image_that_cannot_be_read_by_ocr_is_not_reported_as_clean(tmp_path, monkeypatch):
    image = tmp_path / "shot.png"
    image.write_bytes(b"not really a png")
    monkeypatch.setattr(leak_scan.shutil, "which", lambda name: sys.executable)  # exits nonzero on a png

    assert [c for _, _, c in scan_paths([image], {})] == ["ocr failed"]


def test_animated_media_is_not_sent_to_ocr_which_cannot_read_it(tmp_path, monkeypatch):
    clip = tmp_path / "clip.gif"
    clip.write_bytes(b"GIF89a\x00\x00")
    monkeypatch.setattr(leak_scan.shutil, "which", lambda name: sys.executable)  # would fail if called

    assert scan_paths([clip], {}) == []
