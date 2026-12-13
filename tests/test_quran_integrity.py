"""Quran text integrity, catalog verification, and CC0 asset license tests."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from qvideo.common import (
    AMIRI_QURAN_HASH,
    AMIRI_REGULAR_HASH,
    ASSETS,
    METADATA_HASH,
    TEXT_HASH,
    checked,
)
from qvideo.rendering.scripture import (
    format_arabic_reference,
    format_caption_reference,
    load_catalog,
    passage_text,
    scripture,
)
from qvideo.rendering.sources import load_nature_library, load_timing_index, verify_timing_blob


class QuranIntegrityTests(unittest.TestCase):
    def test_tanzil_scripture_hashes_counts_and_copyright(self):
        chapters, verses = scripture()
        self.assertEqual(len(chapters), 114)
        self.assertEqual(len(verses), 6236)
        checked(ASSETS / "text/quran-uthmani.txt", TEXT_HASH)
        checked(ASSETS / "text/quran-data.xml", METADATA_HASH)
        raw_tail = (ASSETS / "text/quran-uthmani.txt").read_text("utf-8-sig")[-900:]
        self.assertIn("Tanzil Project", raw_tail)
        self.assertIn("Creative Commons Attribution 3.0", raw_tail)

    def test_bundled_fonts_and_ofl_license_verified(self):
        checked(ASSETS / "font/AmiriQuran.ttf", AMIRI_QURAN_HASH)
        checked(ASSETS / "font/Amiri-Regular.ttf", AMIRI_REGULAR_HASH)
        ofl = (ASSETS / "font/OFL.txt").read_text("utf-8")
        self.assertIn("SIL OPEN FONT LICENSE Version 1.1", ofl)

    def test_passage_catalogs_strict_invariants(self):
        c15 = load_catalog("15-20s")
        c10 = load_catalog("10-15s")
        self.assertEqual(len(c15), 269)
        self.assertEqual(len(c10), 249)

        for row in c15:
            self.assertGreater(row["first"], 1)
            self.assertTrue(15000 <= row["duration_ms"] <= 20000)
            self.assertFalse(row["human_verified"])
            self.assertTrue(0 <= row["qua_delta_ms"] <= 500)
            text = passage_text(row["surah"], row["first"], row["last"])
            self.assertTrue(len(text) > 5)

        for row in c10:
            self.assertGreater(row["first"], 1)
            self.assertTrue(10000 <= row["duration_ms"] <= 15000)
            self.assertFalse(row["human_verified"])

    def test_opening_ayah_excluded_and_references_accurate(self):
        with self.assertRaises(ValueError):
            passage_text(1, 1, 1)
        with self.assertRaises(ValueError):
            passage_text(2, 1, 2)
        with self.assertRaises(ValueError):
            passage_text(55, 5, 4)

        self.assertEqual(format_arabic_reference(55, 69, 71), "الرحمن  ٦٩–٧١")
        self.assertEqual(format_arabic_reference(2, 58, 58), "البقرة  ٥٨")
        self.assertEqual(format_caption_reference(55, 69, 71), "سورة الرحمن · الآيات 69–71")
        self.assertEqual(format_caption_reference(2, 58, 58), "سورة البقرة · آية 58")

    def test_nature_library_strictly_cc0(self):
        lib = load_nature_library()
        self.assertEqual(len(lib), 56)
        for item in lib:
            self.assertEqual(item["license"], "https://creativecommons.org/publicdomain/zero/1.0/")
            self.assertEqual(len(item["original_sha256"]), 64)

    def test_timing_index_rejects_tampered_blob(self):
        idx = load_timing_index()
        self.assertEqual(len(idx), 114)
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "timing.json"
            bad.write_text(json.dumps({"surah": 55, "words": []}), encoding="utf-8")
            with self.assertRaises(ValueError):
                verify_timing_blob(bad)


if __name__ == "__main__":
    unittest.main()
