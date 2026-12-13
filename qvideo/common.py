"""Shared constants, cryptographic verification, FFmpeg wrappers, and secret redaction."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
DATA = ROOT / "data"

RECITER = "Muhammad Al-Luhaidan"
RECITER_AR = "الشيخ محمد اللحيدان"
EDITION = "muhammad-luhaidan/r1"

TEXT_HASH = "6933e133dd56db778c801bf738848454e43648105a151e8d84d86a7cae39ec5f"
METADATA_HASH = "8867c1d88191472adec9db694b3cd9f135b1a2ef580574d32cf888dcb22c5c7a"
AMIRI_QURAN_HASH = "5594121cfcd33d05ea4635b7908d15c0eced0c91aa06469a95354b3369ca2949"
AMIRI_REGULAR_HASH = "f810bbd1448031169f237a0de429300bf249d67739800edc3a8587abaed7ffb3"
QUA_ARCHIVE_HASH = "5096bff712afaaf8b452c6f6a05260d9ba669c5c468c41de6e558b2fa7936e50"
PASSAGES_15_20_HASH = "030ab854ab0fed418e884d96ce0cbd87bf118f51ac9ab04e27421a5c4d9036be"
PASSAGES_10_15_HASH = "40ab1053d664e2ec2501699a82d3c9f60445066ba5a049aac094fdb31e971638"
NATURE_LIBRARY_HASH = "da926fd4d674aff20f20dc34f89e063a7fedfbc12761954bfcf91bd37162f03a"
TIMING_INDEX_HASH = "574a0777176536dff87191fb15911ae81a7152bad7556a0f2baccee50cdf1591"

STYLE_DEFAULTS = {
    "handle": "",
    "cta_text": "",
    "overlay": 0.64,
    "text_size": 280,
    "min_text_size": 120,
    "ref_size": 96,
    "cta_size": 72,
    "cta_alpha": 228,
    "cta_y": 1395,
    "username_size": 92,
    "username_y": 1530,
    "safe_margin_x": 120,
    "cta_margin_x": 140,
    "safe_margin_y": 160,
}

_SECRET_ENV_NAMES = (
    "BUFFER_API_KEY",
    "QVIDEO_BUFFER_API_KEY",
    "GITHUB_TOKEN",
    "GH_TOKEN",
)


def digest(path: str | Path) -> str:
    """Return the hex SHA-256 digest of a file."""
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def digest_text(text: str) -> str:
    """Return the hex SHA-256 digest of a UTF-8 string."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def short_hash(value: str) -> str:
    """Return a non-reversible 16-char SHA-256 fingerprint for safe public state tracking."""
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:16]


def checked(path: str | Path, expected: str) -> Path:
    """Verify file SHA-256 against an expected hex digest before use."""
    target = Path(path)
    actual = digest(target)
    if actual != expected.lower():
        raise ValueError(f"Source checksum mismatch for {target.name}: expected {expected[:12]}..., got {actual[:12]}...")
    return target


def now_utc() -> datetime:
    """Return timezone-aware current UTC datetime."""
    return datetime.now(UTC)


def now_iso() -> str:
    """Return ISO-8601 UTC timestamp with second precision."""
    return now_utc().isoformat(timespec="seconds").replace("+00:00", "Z")


def iso_utc(raw_ts: str) -> str:
    """Normalize any ISO-8601 timestamp to canonical UTC milliseconds format."""
    if not raw_ts:
        return ""
    dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def redact(text: object, extra_secrets: tuple[str, ...] = ()) -> str:
    """Scrub API keys, tokens, and Bearer credentials before logging or saving errors."""
    out = str(text)
    candidates = [s for s in extra_secrets if s]
    for env_name in _SECRET_ENV_NAMES:
        val = os.environ.get(env_name, "").strip()
        if val:
            candidates.append(val)
    for sec in candidates:
        if sec in out:
            out = out.replace(sec, "[REDACTED]")
    out = re.sub(r"(?i)(Bearer\s+)[A-Za-z0-9._\-]{8,}", r"\1[REDACTED]", out)
    return out[:1200]


@lru_cache
def tool(name: str) -> str:
    """Locate ffmpeg or ffprobe via QVIDEO_<TOOL> override or PATH."""
    supplied = os.environ.get("QVIDEO_" + name.upper(), "").strip()
    if supplied:
        if Path(supplied).is_file():
            return str(Path(supplied).resolve())
        found_supplied = shutil.which(supplied)
        if found_supplied:
            return found_supplied
        raise ValueError(f"Configured QVIDEO_{name.upper()} not found: {supplied}")
    found = shutil.which(name)
    if found:
        return found
    raise ValueError(f"Install {name} on PATH or set QVIDEO_{name.upper()}")


def run(args: list[object], *, cwd: str | Path | None = None, timeout: int = 3600, with_stderr: bool = False):
    """Run a subprocess safely with DEVNULL stdin and bounded stderr reporting."""
    result = subprocess.run(
        [str(a) for a in args],
        cwd=str(cwd) if cwd is not None else None,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode:
        err = redact(result.stderr.decode("utf-8", "replace")[-2500:])
        raise ValueError(err or "External command failed")
    return (result.stdout, result.stderr) if with_stderr else result.stdout


def probe(path: str | Path) -> dict:
    """Inspect a local media file with ffprobe."""
    return json.loads(
        run(
            [
                tool("ffprobe"),
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-show_format",
                "-show_streams",
                "-of",
                "json",
                path,
            ],
            timeout=60,
        )
    )


def log(event: str, **fields: object) -> None:
    """Emit structured JSON log line to stderr with automatic secret redaction."""
    safe_fields = {k: (redact(v) if isinstance(v, str) else v) for k, v in fields.items()}
    print(json.dumps({"time": now_iso(), "event": event, **safe_fields}, ensure_ascii=False), file=sys.stderr, flush=True)
