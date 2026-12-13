"""Deterministic Arabic Quran captions with accurate Surah/Ayah references and required attributions."""

from __future__ import annotations

from ..common import RECITER_AR
from ..rendering.scripture import format_caption_reference

SUPPORTED_PLATFORMS = ("facebook", "instagram", "tiktok")

_PLATFORM_HASHTAGS = {
    "facebook": "#القرآن_الكريم #تلاوة #محمد_اللحيدان #قرآن #تلاوات_خاشعة #Reels",
    "instagram": "#القرآن_الكريم #تلاوة #محمد_اللحيدان #قرآن #تلاوات_خاشعة #Reels #Quran",
    "tiktok": "#القرآن_الكريم #تلاوة #محمد_اللحيدان #قرآن #تلاوات_خاشعة #Quran #fyp",
}


def build_caption(
    *,
    platform: str,
    surah: int,
    first: int,
    last: int,
    image_author: str = "",
    cta_text: str = "",
) -> str:
    """Build a deterministic, clean Arabic caption preserving required Tanzil & MP3Quran credits.

    Never uses an LLM or generates unverified religious commentary.
    """
    if platform not in SUPPORTED_PLATFORMS:
        raise ValueError(f"Unsupported platform: {platform}")
    header = format_caption_reference(surah, first, last)
    lines = [
        header,
        f"تلاوة {RECITER_AR} (رواية حفص عن عاصم)",
    ]
    if cta_text.strip():
        lines.append("")
        lines.append(cta_text.strip())

    credit_parts = ["تلاوة"]
    if image_author.strip():
        credit_parts.append(f" {image_author.strip()} ")
    lines.extend(["", " · ".join(credit_parts), "", _PLATFORM_HASHTAGS[platform]])
    return "\n".join(lines)
