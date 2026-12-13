"""Bounded, SHA-256-verified fetchers for recitation audio, word timings, and CC0 nature photos."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
import time
from functools import lru_cache
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from PIL import Image, ImageOps

from ..common import (
    DATA,
    EDITION,
    NATURE_LIBRARY_HASH,
    TIMING_INDEX_HASH,
    checked,
    digest,
    log,
    probe,
)
from .scripture import scripture

TIMING_REV = "32957d65bb0548b775661995bfb406c1cea632de"
PORTRAIT_SIZE = (1080, 1920)


@lru_cache
def load_timing_index() -> dict[str, str]:
    """Load the verified Git blob SHA-1 index for pinned word timings."""
    path = checked(DATA / "timing-index.json", TIMING_INDEX_HASH)
    return json.loads(path.read_text("ascii"))


@lru_cache
def load_nature_library() -> tuple[dict, ...]:
    """Load and verify the curated CC0 1.0 portrait nature background library."""
    path = checked(DATA / "nature-library.json", NATURE_LIBRARY_HASH)
    items = json.loads(path.read_text("utf-8"))
    if not isinstance(items, list) or not items:
        raise ValueError("Nature background library is empty")
    for item in items:
        if item.get("license") != "https://creativecommons.org/publicdomain/zero/1.0/":
            raise ValueError(f"Non-CC0 background rejected: {item.get('source')}")
        for req in ("source", "author", "original_url", "original_sha256", "portrait_sha256"):
            if not str(item.get(req, "")).strip():
                raise ValueError(f"Incomplete background metadata ({req})")
    return tuple(items)


def verify_timing_blob(path: str | Path) -> dict:
    """Verify a timing JSON file matches the pinned upstream Git blob SHA-1."""
    raw = Path(path).read_bytes()
    data = json.loads(raw)
    surah = data.get("surah")
    if type(surah) is not int or not 1 <= surah <= 114:
        raise ValueError("Invalid surah in timing file")
    index = load_timing_index()
    oid = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    if oid != index.get(f"{surah:03d}"):
        raise ValueError(f"Timing file for surah {surah} differs from pinned upstream revision")
    return data


def verify_passage_alignment(audio_path: str | Path, timing_path: str | Path, passage: dict) -> dict:
    """Verify that the audio file and passage cut match pinned reciter timings without cutting ayahs."""
    data = verify_timing_blob(timing_path)
    surah = int(passage["surah"])
    first = int(passage["first"])
    last = int(passage["last"])
    start_ms = int(passage["start_ms"])
    end_ms = int(passage["end_ms"])

    if data["surah"] != surah or (data.get("reciter") or {}).get("nameArabic") != "محمد اللحيدان":
        raise ValueError("Timing surah or reciter mismatch")
    expected_url = f"https://cdn.mp3quran.net/audio/{EDITION}/{surah:03d}.mp3"
    source = data.get("audio") or {}
    if source.get("url") != expected_url:
        raise ValueError("Unexpected audio edition URL in timing file")
    if source.get("sha256") != passage["audio_sha256"]:
        raise ValueError("Passage catalog audio SHA-256 disagrees with pinned timing SHA-256")

    checked(audio_path, passage["audio_sha256"])
    streams = [s for s in probe(audio_path)["streams"] if s["codec_type"] == "audio"]
    if len(streams) != 1:
        raise ValueError("Expected a single audio stream in recitation MP3")
    duration_ms = round(float(streams[0]["duration"]) * 1000)
    if abs(duration_ms - source["duration"] * 1000) > 250:
        raise ValueError("Recording duration disagrees with pinned timing file")
    if not (0 <= start_ms < end_ms <= duration_ms):
        raise ValueError("Passage audio cut lies outside recording duration")

    chapters, verses = scripture()
    spans: dict[int, list[int]] = {}
    for word in data.get("words") or []:
        key = str(word.get("key", ""))
        if key.startswith("basmala:"):
            continue
        match = re.fullmatch(r"(\d+):(\d+):(\d+)", key)
        if not match or int(match[1]) != surah:
            raise ValueError(f"Invalid word key in timing file: {key}")
        v = int(match[2])
        if (surah, v) not in verses:
            raise ValueError(f"Unknown verse {surah}:{v} in timing file")
        w_start = round(word["start"] * 1000)
        w_end = round(word["end"] * 1000)
        if v not in spans:
            spans[v] = [w_start, w_end]
        else:
            spans[v][0] = min(spans[v][0], w_start)
            spans[v][1] = max(spans[v][1], w_end)

    if len(spans) != int(chapters[surah]["ayas"]):
        raise ValueError(f"Incomplete verse timing coverage for surah {surah}")

    # Allow small pause-boundary adjustments (<= 500ms) verified by VAD/QUA while forbidding intra-ayah clipping
    # or encroaching on adjacent ayahs beyond the verified inter-ayah pause gap.
    target_start = spans[first][0]
    target_end = spans[last][1]
    if start_ms > target_start + 500 or end_ms < target_end - 500:
        raise ValueError(f"Passage cut {start_ms}-{end_ms}ms clips inside timed ayah range {target_start}-{target_end}ms")
    if first - 1 in spans and start_ms < spans[first - 1][1] - 350:
        raise ValueError("Passage start overlaps previous ayah")
    if last + 1 in spans and end_ms > spans[last + 1][0] + 350:
        raise ValueError("Passage end overlaps next ayah")

    return {
        "audio_url": expected_url,
        "duration_ms": duration_ms,
        "timed_start_ms": target_start,
        "timed_end_ms": target_end,
    }


def download(url: str, path: str | Path, limit_bytes: int, verify_fn) -> Path:
    """Download a file atomically with size cap, bounded retries, and cryptographic verification."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        verify_fn(target)
        return target

    for attempt in range(3):
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as out:
                tmp = Path(out.name)
            req = Request(url, headers={"User-Agent": "QuranAutomationLite/1.0 (+https://github.com/ayoubber/Quran-Automation-Lite)"})
            with urlopen(req, timeout=45) as src, tmp.open("wb") as out:
                total = 0
                while block := src.read(256 * 1024):
                    total += len(block)
                    if total > limit_bytes:
                        raise ValueError(f"Download exceeds size limit ({limit_bytes} bytes)")
                    out.write(block)
            verify_fn(tmp)
            tmp.replace(target)
            tmp = None
            return target
        except (URLError, TimeoutError, ConnectionError, OSError) as exc:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
            if attempt == 2 or (isinstance(exc, HTTPError) and exc.code not in (408, 429, 500, 502, 503, 504)):
                raise
            log("download_retry", attempt=attempt + 1, error=str(exc))
            time.sleep(2**attempt)
        except Exception:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
            raise
    raise RuntimeError("Unreachable download retry loop")


def fetch_surah_sources(cache_dir: str | Path, surah: int) -> dict[str, str]:
    """Download and verify pinned timing JSON and MP3Quran recitation audio for a surah."""
    if not 1 <= int(surah) <= 114:
        raise ValueError("Surah must be in the range 1-114")
    folder = Path(cache_dir) / "sources" / f"{int(surah):03d}"
    folder.mkdir(parents=True, exist_ok=True)
    timing_path = folder / "timing.json"
    audio_path = folder / "original.mp3"

    timing_url = (
        f"https://raw.githubusercontent.com/its3li/quran-word-timings/{TIMING_REV}"
        f"/data/muhammad-al-luhaidan/timings/{int(surah):03d}.json"
    )
    download(timing_url, timing_path, 16 * 1024**2, verify_timing_blob)
    data = verify_timing_blob(timing_path)
    if data["surah"] != int(surah):
        raise ValueError("Cached timing file belongs to a different surah")

    audio_url = f"https://cdn.mp3quran.net/audio/{EDITION}/{int(surah):03d}.mp3"
    if data["audio"]["url"] != audio_url:
        raise ValueError("Unexpected audio URL in pinned timing file")
    expected_sha = data["audio"]["sha256"]
    download(audio_url, audio_path, 512 * 1024**2, lambda p: checked(p, expected_sha))
    return {
        "audio": str(audio_path),
        "timing": str(timing_path),
        "audio_sha256": expected_sha,
        "audio_url": audio_url,
    }


def _sidecar_path(portrait_path: Path) -> Path:
    return portrait_path.with_suffix(".orig.sha256")


def _verified_portrait_hash(portrait_path: Path, portrait_sha256: str, original_sha256: str) -> str:
    if not portrait_path.is_file():
        return ""
    actual = digest(portrait_path)
    if actual == portrait_sha256:
        return actual
    sidecar = _sidecar_path(portrait_path)
    if sidecar.is_file() and sidecar.read_text("ascii").strip() == f"{original_sha256}:{actual}":
        return actual
    return ""


def fetch_nature_background(cache_dir: str | Path, image_info: dict) -> tuple[Path, str]:
    """Download, verify SHA-256, and crop a CC0 nature photo to 1080x1920 portrait."""
    nat_dir = Path(cache_dir) / "nature"
    nat_dir.mkdir(parents=True, exist_ok=True)
    slug = image_info["source"].rstrip("/").split("/")[-1]
    portrait_path = nat_dir / f"{slug}.jpg"

    existing_hash = _verified_portrait_hash(
        portrait_path, image_info["portrait_sha256"], image_info["original_sha256"]
    )
    if existing_hash:
        return portrait_path, existing_hash

    with tempfile.TemporaryDirectory(dir=nat_dir) as td:
        raw_src = Path(td) / "source.jpg"
        download(
            image_info["original_url"],
            raw_src,
            15_000_000,
            lambda p: checked(p, image_info["original_sha256"]),
        )
        with Image.open(raw_src) as im:
            crop = ImageOps.fit(
                ImageOps.exif_transpose(im).convert("RGB"),
                PORTRAIT_SIZE,
                Image.Resampling.LANCZOS,
            )
        tmp_out = Path(td) / "portrait.jpg"
        crop.save(tmp_out, "JPEG", quality=90, optimize=True)
        actual_sha = digest(tmp_out)
        tmp_sidecar = Path(td) / "portrait.orig.sha256"
        tmp_sidecar.write_text(f"{image_info['original_sha256']}:{actual_sha}\n", encoding="ascii")
        tmp_out.replace(portrait_path)
        tmp_sidecar.replace(_sidecar_path(portrait_path))
    return portrait_path, actual_sha
