"""Verified Tanzil 1.1 Uthmani scripture loader and pre-screened passage catalogs."""

from __future__ import annotations

import csv
import xml.etree.ElementTree as ET
from functools import lru_cache

from ..common import (
    ASSETS,
    DATA,
    EDITION,
    METADATA_HASH,
    PASSAGES_10_15_HASH,
    PASSAGES_15_20_HASH,
    QUA_ARCHIVE_HASH,
    TEXT_HASH,
    checked,
)

DURATION_PROFILES = {
    "15-20s": {
        "file": "passages-15-20s.csv",
        "sha256": PASSAGES_15_20_HASH,
        "min_ms": 15000,
        "max_ms": 20000,
        "expected_scope": "youtube_annual_15_20s",
    },
    "10-15s": {
        "file": "passages-10-15s.csv",
        "sha256": PASSAGES_10_15_HASH,
        "min_ms": 10000,
        "max_ms": 15000,
        "expected_scope": "automated_evidence_qua",
    },
}

_ARABIC_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


@lru_cache
def scripture() -> tuple[dict[int, dict[str, str]], dict[tuple[int, int], str]]:
    """Load and cryptographically verify the verbatim Tanzil 1.1 Uthmani text and surah metadata."""
    metadata_path = checked(ASSETS / "text/quran-data.xml", METADATA_HASH)
    chapters = {int(s.get("index")): dict(s.attrib) for s in ET.parse(metadata_path).findall("./suras/sura")}
    verses: dict[tuple[int, int], str] = {}
    text_path = checked(ASSETS / "text/quran-uthmani.txt", TEXT_HASH)
    for line in text_path.read_text("utf-8-sig").splitlines():
        if line and not line.startswith("#"):
            surah_str, ayah_str, text = line.split("|", 2)
            verses[(int(surah_str), int(ayah_str))] = text
    if len(chapters) != 114 or len(verses) != 6236:
        raise ValueError("Incomplete Tanzil Uthmani edition")
    return chapters, verses


def passage_text(surah: int, first: int, last: int) -> str:
    """Return exact verbatim Uthmani text for complete consecutive ayahs (first..last).

    Autonomous selection excludes opening verse 1 (which stores an unnumbered basmala
    prefix in surahs other than 1 and 9 in Tanzil txt-2).
    """
    if first <= 1:
        raise ValueError("Opening ayah (verse 1) is excluded to guarantee exact direct recitation without basmala drift")
    if last < first:
        raise ValueError(f"Invalid verse range {first}-{last}")
    chapters, verses = scripture()
    if surah not in chapters:
        raise ValueError(f"Invalid surah number: {surah}")
    max_ayah = int(chapters[surah]["ayas"])
    if last > max_ayah:
        raise ValueError(f"Ayah {last} exceeds surah {surah} count ({max_ayah})")
    return " ".join(verses[(surah, v)] for v in range(first, last + 1))


def passage_key(surah: int, first: int, last: int) -> str:
    """Canonical deterministic key identifying a Quran passage."""
    return f"{int(surah):03d}:{int(first)}-{int(last)}"


def format_arabic_reference(surah: int, first: int, last: int) -> str:
    """Format Surah name and Arabic-Indic ayah reference for on-screen display."""
    chapters, _ = scripture()
    surah_name = chapters[int(surah)]["name"]
    numbers = str(int(first)) if int(first) == int(last) else f"{int(first)}–{int(last)}"
    return f"{surah_name}  {numbers.translate(_ARABIC_DIGITS)}"


def format_caption_reference(surah: int, first: int, last: int) -> str:
    """Format clear Arabic Surah and verse reference for social media captions."""
    chapters, _ = scripture()
    surah_name = chapters[int(surah)]["name"]
    if int(first) == int(last):
        return f"سورة {surah_name} · آية {int(first)}"
    return f"سورة {surah_name} · الآيات {int(first)}–{int(last)}"


@lru_cache
def load_catalog(duration_profile: str = "15-20s") -> tuple[dict, ...]:
    """Load and verify a curated passage catalog with strict integrity & Quran accuracy checks."""
    if duration_profile not in DURATION_PROFILES:
        raise ValueError(f"Unsupported duration profile '{duration_profile}' (choose '15-20s' or '10-15s')")
    spec = DURATION_PROFILES[duration_profile]
    csv_path = checked(DATA / spec["file"], spec["sha256"])
    chapters, verses = scripture()

    passages: list[dict] = []
    seen_keys: set[str] = set()
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("edition") != EDITION or row.get("text_sha256") != TEXT_HASH:
                raise ValueError(f"Catalog row has unexpected edition or text checksum: {row}")
            if row.get("scope") != spec["expected_scope"]:
                raise ValueError(f"Catalog row scope mismatch: {row.get('scope')}")
            if row.get("qua_archive_sha256", "").strip() != QUA_ARCHIVE_HASH:
                raise ValueError("Catalog row QUA cross-check hash mismatch")
            if row.get("human_verified", "").strip().lower() != "false":
                raise ValueError("Automated catalog row must explicitly keep human_verified=false")

            surah = int(row["surah"])
            first = int(row["first"])
            last = int(row["last"])
            start_ms = int(row["start_ms"])
            end_ms = int(row["end_ms"])
            dur_ms = end_ms - start_ms
            qua_delta_ms = int(row["qua_delta_ms"])

            if not (1 <= surah <= 114 and 1 < first <= last <= int(chapters[surah]["ayas"])):
                raise ValueError(f"Invalid verse bounds in catalog: {surah}:{first}-{last}")
            if not (0 <= start_ms < end_ms and spec["min_ms"] <= dur_ms <= spec["max_ms"]):
                raise ValueError(f"Passage duration {dur_ms}ms outside {duration_profile} bounds for {surah}:{first}-{last}")
            if not (0 <= qua_delta_ms <= 500):
                raise ValueError(f"Passage alignment delta {qua_delta_ms}ms exceeds 500ms tolerance")
            for v in range(first, last + 1):
                if (surah, v) not in verses:
                    raise ValueError(f"Missing verse {surah}:{v} in Tanzil text")

            pkey = passage_key(surah, first, last)
            if pkey in seen_keys:
                continue
            seen_keys.add(pkey)
            passages.append(
                {
                    "passage_key": pkey,
                    "edition": EDITION,
                    "duration_profile": duration_profile,
                    "surah": surah,
                    "surah_name": chapters[surah]["name"],
                    "first": first,
                    "last": last,
                    "start_ms": start_ms,
                    "end_ms": end_ms,
                    "duration_ms": dur_ms,
                    "audio_sha256": row["audio_sha256"].strip().lower(),
                    "qsu_id": row.get("qsu_id", "").strip(),
                    "qua_delta_ms": qua_delta_ms,
                    "human_verified": False,
                }
            )
    if not passages:
        raise ValueError(f"No valid passages loaded from {csv_path.name}")
    return tuple(passages)
