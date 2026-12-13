"""Strict post-render media, Quran text integrity, and recitation waveform quality control."""

from __future__ import annotations

import array
import math
from pathlib import Path

from ..common import TEXT_HASH, checked, probe, run, tool
from ..rendering.scripture import passage_text


def decode_pcm_8k(path: str | Path, start_ms: int, end_ms: int) -> array.array:
    """Decode an audio interval to mono 8 kHz signed 16-bit PCM samples."""
    args = [
        tool("ffmpeg"),
        "-v",
        "error",
        "-i",
        path,
        "-ss",
        str(start_ms / 1000.0),
        "-map",
        "0:a:0",
        "-t",
        str((end_ms - start_ms) / 1000.0),
        "-ac",
        "1",
        "-ar",
        "8000",
        "-f",
        "s16le",
        "-",
    ]
    samples = array.array("h")
    samples.frombytes(run(args, timeout=120))
    return samples


def is_quiet(samples: array.array) -> bool:
    """Detect silent or near-silent audio segments (RMS < 180 on 16-bit PCM)."""
    if not samples:
        return True
    rms = math.sqrt(sum(x * x for x in samples) / len(samples))
    return rms < 180.0


def verify_source_audio_interval(audio_path: str | Path, start_ms: int, end_ms: int) -> array.array:
    """Verify the source audio interval is non-silent, full-length, and has no dead leading silence."""
    samples = decode_pcm_8k(audio_path, start_ms, end_ms)
    expected_samples = (end_ms - start_ms) * 8
    if abs(len(samples) - expected_samples) > 640 or is_quiet(samples):
        raise ValueError("Source audio interval is absent, quiet, or truncated")
    if is_quiet(samples[:3200]):
        raise ValueError("Source audio has unresolved leading silence (>= 400ms)")
    return samples


def validate_mp4_streams(path: str | Path, expected_ms: int) -> float:
    """Verify MP4 container, 1080x1920 30fps H.264 yuv420p video, AAC audio, and duration."""
    data = probe(path)
    video_streams = [s for s in data["streams"] if s["codec_type"] == "video"]
    audio_streams = [s for s in data["streams"] if s["codec_type"] == "audio"]
    if len(data["streams"]) != 2 or len(video_streams) != 1 or len(audio_streams) != 1:
        raise ValueError("Expected exactly one video stream and one audio stream")

    v, a = video_streams[0], audio_streams[0]
    if "mp4" not in data["format"]["format_name"].split(",") or v.get("sample_aspect_ratio", "1:1") != "1:1":
        raise ValueError("Expected a square-pixel MP4 container")
    actual_sig = (v["codec_name"], v["width"], v["height"], v["avg_frame_rate"], v["pix_fmt"], a["codec_name"])
    expected_sig = ("h264", 1080, 1920, "30/1", "yuv420p", "aac")
    if actual_sig != expected_sig:
        raise ValueError(f"Unexpected stream format {actual_sig}, expected {expected_sig}")

    target_s = expected_ms / 1000.0
    for stream in (v, a, data["format"]):
        dur = float(stream["duration"])
        if abs(dur - target_s) > 0.08:
            raise ValueError(f"Stream duration {dur:.3f}s disagrees with target {target_s:.3f}s")
    return float(data["format"]["duration"])


def run_output_qc(
    *,
    mp4_path: str | Path,
    passage: dict,
    audio_path: str | Path,
    bg_path: str | Path,
    bg_hash: str,
    rendered_text: str,
) -> dict:
    """Execute complete post-render QC: checksums, verbatim text, full decode, and >= 0.97 audio match."""
    surah = int(passage["surah"])
    first = int(passage["first"])
    last = int(passage["last"])
    start_ms = int(passage["start_ms"])
    end_ms = int(passage["end_ms"])
    ms = end_ms - start_ms

    checked(audio_path, passage["audio_sha256"])
    checked(bg_path, bg_hash)

    expected_full = passage_text(surah, first, last)
    if not rendered_text or rendered_text != expected_full:
        raise ValueError("Rendered Quran text does not exactly match complete verbatim Tanzil edition")
    if first <= 1:
        raise ValueError("Opening ayah (verse 1) is prohibited in autonomous output")

    duration = validate_mp4_streams(mp4_path, ms)
    run([tool("ffmpeg"), "-v", "error", "-xerror", "-i", mp4_path, "-map", "0:v", "-an", "-f", "null", "-"], timeout=120)

    src = verify_source_audio_interval(audio_path, start_ms, end_ms)
    out = decode_pcm_8k(mp4_path, 0, ms)
    n = min(len(src), len(out))
    if n < 8000 or abs(len(src) - len(out)) > 640:
        raise ValueError("Decoded output recitation length disagrees with source interval")

    a_samples = src[80 : n - 80 : 4]
    b_samples = out[80 : n - 80 : 4]
    energy = sum(x * x for x in a_samples) * sum(x * x for x in b_samples)
    correlation = (
        sum(x * y for x, y in zip(a_samples, b_samples, strict=True)) / math.sqrt(energy) if energy else 0.0
    )
    if correlation < 0.97:
        raise ValueError(f"AAC audio correlation {correlation:.4f} is below 0.97 threshold")

    return {
        "duration_s": round(duration, 3),
        "audio_correlation": round(correlation, 6),
        "full_video_decode": True,
        "text_sha256": TEXT_HASH,
        "audio_sha256": passage["audio_sha256"],
        "image_sha256": bg_hash,
    }
