"""Find personal data and secrets in demo assets and docs (standard library only).

Findings name a category and a location, never the matched value. The block list
of local identifiers is built in memory and is never written anywhere. Images are
also read with OCR when tesseract is installed; GIF and video frames are not.

Usage: python scripts/demo/leak_scan.py [paths ...]
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import socket
import struct
import subprocess
import sys
import zlib
from fnmatch import fnmatch
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}  # still images, which tesseract can read
MEDIA_SUFFIXES = IMAGE_SUFFIXES | {".gif", ".mp4", ".webm"}

# Deliberate, already-public authorship: (file pattern, start of the line). Names only.
ATTRIBUTION = (("LICENSE", "Copyright "), ("scenarios/*.yaml", "author:"), ("scenarios/README.md", "*Built by "))

_PATTERNS = {
    "api key": r"\b(?:sk-[A-Za-z0-9_-]{8,}|sk_live_[A-Za-z0-9]{8,})",
    "github token": r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})",
    "slack token": r"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    "google key": r"\bAIza[A-Za-z0-9_-]{30,}",
    "hugging face token": r"\bhf_[A-Za-z0-9]{20,}",
    "aws key": r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
    "bearer token": r"(?i)\bbearer [A-Za-z0-9._~+/-]{16,}",
    "jwt": r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}",
    "password": r"(?i)\bpassword\s*=\s*['\"]?[^\s'\"<>{}$()]{6,}",
    "url credentials": r"\b[a-z][a-z0-9+.-]*://[^\s/:@'\"]+:[^\s/@'\"]+@",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----",
    "private ip": r"(?<![\d.])(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}(?!\.?\d)",
    "home path": r"(?:/(?:Users|home|Volumes)/|/root/|[A-Za-z]:\\{1,2}Users\\{1,2})[A-Za-z0-9._-]+",
}
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
# RFC 2606 names, plus the placeholder host in the demo shell prompt.
_EXAMPLE_DOMAIN = re.compile(r"(?:^|\.)(?:example\.(?:com|net|org)|(?:[a-z0-9-]+\.)?example|test|invalid)$")


def scan_text(text: str, blocklist: Dict[str, str], allowed: Sequence[str] = ()) -> List[str]:
    """Return the sorted categories of everything sensitive in `text`."""
    for public in allowed:  # e.g. the repository's own public URL, needed by `git clone`
        text = text.replace(public, "")
    found = {name for name, pattern in _PATTERNS.items() if re.search(pattern, text)}
    if any(not _EXAMPLE_DOMAIN.search(m.group(1).lower()) for m in _EMAIL.finditer(text)):
        found.add("email")
    lowered = text.lower()
    found.update(category for value, category in blocklist.items() if value.lower() in lowered)
    return sorted(found)


def _png_text(data: bytes) -> bytes:
    """The decompressed text of a PNG's zTXt and iTXt chunks."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return b""
    texts, offset = [], 8
    while offset + 12 <= len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        kind, body = data[offset + 4:offset + 8], data[offset + 8:offset + 8 + length]
        offset += 12 + length
        try:
            if kind == b"zTXt":
                texts.append(zlib.decompress(body.partition(b"\x00")[2][1:]))
            elif kind == b"iTXt":
                rest = body.partition(b"\x00")[2]
                if rest[:1] == b"\x01":
                    texts.append(zlib.decompress(rest[2:].split(b"\x00", 2)[2]))
        except (zlib.error, IndexError):
            continue
    return b"\n".join(texts)


def scan_bytes(data: bytes, blocklist: Dict[str, str]) -> List[str]:
    """Scan a binary file: printable runs, compressed PNG text and encoded identifiers."""
    data = data + b"\x00" + _png_text(data)
    runs = re.findall(rb"[\x20-\x7e]{4,}", data)
    found = set(scan_text("\n".join(run.decode("ascii") for run in runs), blocklist))
    lowered = data.lower()
    for value, category in blocklist.items():
        if any(value.lower().encode(encoding) in lowered for encoding in ("utf-8", "utf-16-le", "utf-16-be")):
            found.add(category)
    return sorted(found)


def is_attribution(path: Path, line: str, category: str) -> bool:
    if category not in {"git user.name", "os user"} or not path.is_relative_to(REPO_ROOT):
        return False
    name = path.relative_to(REPO_ROOT).as_posix()
    return any(fnmatch(name, pattern) and line.startswith(start) for pattern, start in ATTRIBUTION)


def scan_paths(
    paths: Iterable[Path], blocklist: Dict[str, str], allowed: Sequence[str] = ()
) -> List[Tuple[Path, int, str]]:
    """Scan files and directories; return (path, line, category). Line 0 means a binary file."""
    findings = []
    for given in paths:
        for path in sorted(p for p in given.rglob("*") if p.is_file()) if given.is_dir() else [given]:
            data = path.read_bytes()
            suffix = path.suffix.lower()
            if suffix in MEDIA_SUFFIXES or b"\x00" in data:
                categories = set(scan_bytes(data, blocklist))
                if suffix in IMAGE_SUFFIXES:
                    text = ocr_text(path)
                    # An image that could not be read has not been checked.
                    categories.update(["ocr failed"] if text is None else scan_text(text, blocklist))
                found = [(path, 0, category) for category in sorted(categories)]
            else:
                lines = data.decode("utf-8", errors="replace").splitlines()
                found = [(path, number, category) for number, line in enumerate(lines, start=1)
                         for category in scan_text(line, blocklist, allowed)
                         if not is_attribution(path.resolve(), line, category)]
            findings += found
    return findings


def _output(*command: str) -> str:
    try:
        return subprocess.run(
            command, capture_output=True, text=True, errors="replace", timeout=10, cwd=REPO_ROOT
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def ocr_text(path: Path) -> Optional[str]:
    """Text visible in an image; empty without tesseract, None if tesseract failed."""
    tool = shutil.which("tesseract")
    if not tool:
        return ""
    try:
        result = subprocess.run(
            [tool, str(path.resolve()), "-"], capture_output=True, text=True, errors="replace", timeout=120
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def env_values(text: str) -> List[str]:
    """The values assigned in a .env file."""
    values = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#") or "=" not in line:
            continue
        value = line.partition("=")[2].strip()
        if value and value[0] in "\"'":
            value = value[1:].split(value[0])[0]
        else:
            value = value.split(" #")[0].strip()
        values.append(value)
    return values


def build_blocklist() -> Dict[str, str]:
    """Local identifiers that must not appear in anything published."""
    candidates = [
        (os.environ.get("USER") or os.environ.get("USERNAME"), "os user"),
        (str(Path.home()), "home path"),
        (str(REPO_ROOT.parent), "local folder"),
        (socket.gethostname(), "hostname"),
        (platform.node().split(".")[0], "hostname"),
        (_output("git", "config", "user.name"), "git user.name"),
        (_output("git", "config", "user.email"), "git user.email"),
    ]
    for env_file in {*REPO_ROOT.glob(".env*"), *REPO_ROOT.glob("*.env")}:
        if env_file.is_file():
            text = env_file.read_text(encoding="utf-8", errors="ignore")
            candidates += [(value, ".env value") for value in env_values(text)]
    # Very short values would match ordinary words.
    return {value: category for value, category in candidates if value and len(value) >= 4}


def public_prefix(remote: str) -> Tuple[str, ...]:
    """`github.com/<owner>/<repo>` of the origin remote, which is public by design."""
    match = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", remote)
    return (f"github.com/{match.group(1)}/{match.group(2)}",) if match else ()


def public_urls() -> Tuple[str, ...]:
    return public_prefix(_output("git", "remote", "get-url", "origin"))


def default_paths() -> List[Path]:
    """Everything that is, or could be, committed: tracked and untracked but not ignored."""
    # -z keeps non-ASCII names intact; git quotes them otherwise and they would be skipped.
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        capture_output=True, timeout=30, cwd=REPO_ROOT, check=True,
    ).stdout
    paths = [REPO_ROOT / os.fsdecode(name) for name in listed.split(b"\0") if name]
    paths = [path for path in paths if path.is_file()]
    if not paths:
        raise SystemExit("leak scan: git listed no files; pass the paths to scan")
    return paths


def main(argv: List[str]) -> int:
    paths = [Path(a).resolve() for a in argv] or default_paths()
    findings = scan_paths(paths, build_blocklist(), public_urls())
    for path, line, category in findings:
        shown = path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path.name
        print(f"LEAK {shown}:{line} [{category}]")
    if not shutil.which("tesseract"):
        print("Note: tesseract not found, so text inside images was not read")
    print(f"Scanned {len(paths)} paths: {len(findings)} findings")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
