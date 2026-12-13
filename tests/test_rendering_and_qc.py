"""Audio alignment, real FFmpeg/libass rendering, zero-truncation, and FFprobe QC tests."""

from __future__ import annotations

import hashlib
import json
import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from PIL import Image

from qvideo.common import EDITION, ROOT, digest, run, tool
from qvideo.quality.qc import run_output_qc, validate_mp4_streams, verify_source_audio_interval
from qvideo.rendering.engine import (
    PassageLayoutOverflowError,
    capabilities,
    compose_still_frame,
    render_quran_video,
)
from qvideo.rendering.scripture import passage_text
from qvideo.rendering.sources import verify_passage_alignment


def _make_tone_mp3(path: Path, *, duration_s: float = 18.0, silent_start_s: float = 0.0) -> str:
    """Create a real non-silent MP3 test fixture using FFmpeg (offline, deterministic)."""
    wav = path.with_suffix(".wav")
    rate = 16000
    n_samples = int(duration_s * rate)
    silent_samples = int(silent_start_s * rate)
    with wave.open(str(wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        frames = bytearray()
        for i in range(n_samples):
            if i < silent_samples:
                val = 0
            else:
                val = int(12000 * math.sin(2 * math.pi * 440 * i / rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    run([tool("ffmpeg"), "-v", "error", "-y", "-i", wav, "-c:a", "libmp3lame", "-b:a", "128k", path], timeout=60)
    wav.unlink(missing_ok=True)
    return digest(path)


def _make_bg_jpg(path: Path, color: tuple[int, int, int] = (24, 48, 42)) -> str:
    img = Image.new("RGB", (1080, 1920), color)
    img.save(path, "JPEG", quality=92)
    return digest(path)


class RenderingAndQCTests(unittest.TestCase):
    def test_ffmpeg_capabilities(self):
        caps = capabilities()
        self.assertEqual(caps["encoder"], "libx264")
        self.assertIn("ffmpeg", caps["ffmpeg"].lower())

    def test_all_four_layout_modes_and_contrast_guard(self):
        text = passage_text(55, 69, 71)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dark_bg = root / "dark.jpg"
            dark_hash = _make_bg_jpg(dark_bg, (32, 58, 50))
            cache = root / "cache"

            # 1. Handle + CTA
            f1, qc1 = compose_still_frame(
                verse_text=text,
                surah=55,
                first=69,
                last=71,
                bg_path=dark_bg,
                bg_hash=dark_hash,
                cache_dir=cache,
                style={"handle": "@quran_test", "cta_text": "أعجبك المقطع؟ شاركه ليكون صدقة جارية"},
            )
            self.assertTrue(f1.is_file())
            self.assertGreaterEqual(qc1["minimum_contrast"], 4.5)
            self.assertGreaterEqual(qc1["cta_contrast"], 4.5)
            self.assertIsNotNone(qc1["boxes"]["cta_bbox"])
            self.assertIsNotNone(qc1["boxes"]["handle_bbox"])

            # 2. Handle only
            _, qc2 = compose_still_frame(
                verse_text=text,
                surah=55,
                first=69,
                last=71,
                bg_path=dark_bg,
                bg_hash=dark_hash,
                cache_dir=cache,
                style={"handle": "@quran_test", "cta_text": ""},
            )
            self.assertIsNone(qc2["boxes"]["cta_bbox"])
            self.assertIsNotNone(qc2["boxes"]["handle_bbox"])

            # 3. CTA only
            _, qc3 = compose_still_frame(
                verse_text=text,
                surah=55,
                first=69,
                last=71,
                bg_path=dark_bg,
                bg_hash=dark_hash,
                cache_dir=cache,
                style={"handle": "", "cta_text": "شاركه ليكون صدقة جارية"},
            )
            self.assertIsNotNone(qc3["boxes"]["cta_bbox"])
            self.assertIsNone(qc3["boxes"]["handle_bbox"])

            # 4. Neither handle nor CTA
            _, qc4 = compose_still_frame(
                verse_text=text,
                surah=55,
                first=69,
                last=71,
                bg_path=dark_bg,
                bg_hash=dark_hash,
                cache_dir=cache,
                style={"handle": "", "cta_text": ""},
            )
            self.assertIsNone(qc4["boxes"]["cta_bbox"])
            self.assertIsNone(qc4["boxes"]["handle_bbox"])

            # 5. Low contrast white background with tiny overlay must be rejected
            bright_bg = root / "white.jpg"
            bright_hash = _make_bg_jpg(bright_bg, (255, 255, 255))
            with self.assertRaises(ValueError):
                compose_still_frame(
                    verse_text=text,
                    surah=55,
                    first=69,
                    last=71,
                    bg_path=bright_bg,
                    bg_hash=bright_hash,
                    cache_dir=cache,
                    style={"overlay": 0.1, "handle": "@quran_test"},
                )

    def test_zero_arbitrary_verse_truncation(self):
        # Ayat al-Dayn (2:282) is far too long for a single static screen; must raise overflow error, NEVER truncate.
        long_verse = passage_text(2, 282, 282)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bg = root / "bg.jpg"
            bg_hash = _make_bg_jpg(bg)
            with self.assertRaises(PassageLayoutOverflowError):
                compose_still_frame(
                    verse_text=long_verse,
                    surah=2,
                    first=282,
                    last=282,
                    bg_path=bg,
                    bg_hash=bg_hash,
                    cache_dir=root / "cache",
                    style={"handle": "@quran_test", "cta_text": "شاركه"},
                )

    def test_alignment_verification_and_real_mp4_encode_qc(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mp3 = root / "surah112.mp3"
            mp3_sha = _make_tone_mp3(mp3, duration_s=20.0)
            bg = root / "bg.jpg"
            _make_bg_jpg(bg)

            # Build realistic 4-ayah Surah 112 timing payload
            timing_obj = {
                "surah": 112,
                "reciter": {"nameArabic": "محمد اللحيدان"},
                "audio": {
                    "url": f"https://cdn.mp3quran.net/audio/{EDITION}/112.mp3",
                    "sha256": mp3_sha,
                    "duration": 20.0,
                },
                "words": [
                    {"key": "112:1:1", "ayah": "112:1", "position": 1, "start": 0.5, "end": 2.0},
                    {"key": "112:2:1", "ayah": "112:2", "position": 1, "start": 2.5, "end": 7.5},
                    {"key": "112:3:1", "ayah": "112:3", "position": 1, "start": 8.0, "end": 13.0},
                    {"key": "112:4:1", "ayah": "112:4", "position": 1, "start": 13.5, "end": 18.0},
                ],
            }
            timing_file = root / "timing.json"
            raw_bytes = json.dumps(timing_obj).encode("utf-8")
            timing_file.write_bytes(raw_bytes)
            blob_oid = hashlib.sha1(b"blob " + str(len(raw_bytes)).encode("ascii") + b"\0" + raw_bytes).hexdigest()

            passage = {
                "passage_key": "112:2-4",
                "surah": 112,
                "first": 2,
                "last": 4,
                "start_ms": 2400,
                "end_ms": 18100,
                "audio_sha256": mp3_sha,
            }
            image_info = {
                "source": "https://example.org/cc0-test",
                "author": "Test Photographer",
                "license": "https://creativecommons.org/publicdomain/zero/1.0/",
            }

            with patch("qvideo.rendering.sources.load_timing_index", return_value={"112": blob_oid}):
                # Valid alignment passes
                info = verify_passage_alignment(mp3, timing_file, passage)
                self.assertEqual(info["timed_start_ms"], 2500)
                self.assertEqual(info["timed_end_ms"], 18000)

                # Clipped ayah cut rejected
                bad_clip = {**passage, "start_ms": 3500}
                with self.assertRaises(ValueError):
                    verify_passage_alignment(mp3, timing_file, bad_clip)

                # Overlapping previous ayah rejected
                bad_overlap = {**passage, "start_ms": 1000}
                with self.assertRaises(ValueError):
                    verify_passage_alignment(mp3, timing_file, bad_overlap)

                # Full real MP4 render + FFprobe + audio correlation QC
                out_mp4 = root / "rendered.mp4"
                preview_png = root / "preview.png"
                res = render_quran_video(
                    passage,
                    image_info,
                    out_mp4,
                    cache_dir=root / "cache",
                    handle="@test_handle",
                    cta_text="شاركه ليكون صدقة جارية",
                    preview_png=preview_png,
                    audio_path_override=mp3,
                    timing_path_override=timing_file,
                    bg_path_override=bg,
                )
                self.assertTrue(out_mp4.is_file())
                self.assertTrue(preview_png.is_file())
                self.assertTrue(res["complete_passage_untruncated"])
                self.assertGreaterEqual(res["qc"]["audio_correlation"], 0.97)
                self.assertAlmostEqual(validate_mp4_streams(out_mp4, 15700), 15.7, delta=0.08)

                # QC rejects truncated rendered text
                with self.assertRaises(ValueError):
                    run_output_qc(
                        mp4_path=out_mp4,
                        passage=passage,
                        audio_path=mp3,
                        bg_path=bg,
                        bg_hash=res["image_sha256"],
                        rendered_text=res["verse_text"].rsplit(" ", 1)[0],
                    )

            # Leading silence audio must be rejected by QC
            silent_mp3 = root / "silent_lead.mp3"
            _make_tone_mp3(silent_mp3, duration_s=6.0, silent_start_s=1.0)
            with self.assertRaises(ValueError):
                verify_source_audio_interval(silent_mp3, 0, 5000)

    def test_real_generated_samples_if_present(self):
        samples_dir = ROOT / "samples"
        if not samples_dir.is_dir():
            return
        mp4s = sorted(samples_dir.glob("preview-*.mp4"))
        if not mp4s:
            return
        self.assertGreaterEqual(len(mp4s), 3)
        for mp4 in mp4s:
            self.assertGreater(mp4.stat().st_size, 100_000)


if __name__ == "__main__":
    unittest.main()
