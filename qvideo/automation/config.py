"""Strictly validated non-sensitive user configuration stored automatically from workflow inputs."""

from __future__ import annotations

import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..publishing.buffer_client import SUPPORTED_PLATFORMS
from ..rendering.scripture import DURATION_PROFILES

DEFAULT_POSTING_TIMES = ("09:00", "17:00", "21:00")
DEFAULT_CTA_PRESET = "أعجبك المقطع؟ شاركه ليكون صدقة جارية"

DEFAULT_CONFIG = {
    "schema_version": 1,
    "handle": "",
    "timezone": "UTC",
    "videos_per_day": 3,
    "posting_times": list(DEFAULT_POSTING_TIMES),
    "duration_profile": "15-20s",
    "enabled_platforms": list(SUPPORTED_PLATFORMS),
    "cta_text": "",
    "channel_selectors": {
        "facebook": "",
        "instagram": "",
        "tiktok": "",
    },
}


def validate_handle(raw: str) -> str:
    """Validate optional social handle (blank or @handle, max 30 chars, no ASS injection chars)."""
    val = (raw or "").strip()
    if not val:
        return ""
    if not val.startswith("@"):
        val = "@" + val
    if not re.fullmatch(r"@[A-Za-z0-9._]{1,30}", val):
        raise ValueError(
            f"Invalid account handle '{raw}': use letters, digits, dots, or underscores (1-30 chars, e.g. @my_quran_page)"
        )
    return val


def validate_timezone(raw: str) -> str:
    """Validate an IANA timezone identifier (e.g. Africa/Algiers, Asia/Riyadh, UTC)."""
    tz = (raw or "").strip() or "UTC"
    try:
        ZoneInfo(tz)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(
            f"Invalid IANA timezone '{tz}' (examples: Africa/Algiers, Asia/Riyadh, Africa/Cairo, Europe/Paris, UTC)"
        ) from exc
    return tz


def validate_videos_per_day(raw: int | str) -> int:
    """Validate daily publishing volume (1 to 3 videos/day per platform on Buffer Free tier)."""
    try:
        count = int(str(raw).strip())
    except (ValueError, TypeError) as exc:
        raise ValueError(f"videos_per_day must be an integer between 1 and 3 (got '{raw}')") from exc
    if not 1 <= count <= 3:
        raise ValueError("videos_per_day must be between 1 and 3 (Buffer Free plan holds up to 10 queued posts per channel)")
    return count


def validate_posting_times(raw: str | list[str] | tuple[str, ...], videos_per_day: int) -> list[str]:
    """Validate comma-separated or list HH:MM posting times in 24-hour format."""
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",") if part.strip()]
    elif isinstance(raw, (list, tuple)):
        items = [str(part).strip() for part in raw if str(part).strip()]
    else:
        raise ValueError("posting_times must be a comma-separated string or list of HH:MM times")

    parsed: list[tuple[int, int, str]] = []
    seen: set[str] = set()
    for item in items:
        match = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", item)
        if not match:
            raise ValueError(f"Invalid posting time '{item}': use 24-hour HH:MM format (e.g. 09:00,17:00,21:00)")
        hour, minute = int(match[1]), int(match[2])
        canonical = f"{hour:02d}:{minute:02d}"
        if canonical in seen:
            raise ValueError(f"Duplicate posting time '{canonical}'")
        seen.add(canonical)
        parsed.append((hour, minute, canonical))

    if len(parsed) < videos_per_day:
        raise ValueError(
            f"Provide at least {videos_per_day} unique posting times (received {len(parsed)}: {', '.join(p[2] for p in parsed) or 'none'})"
        )
    parsed.sort()
    return [p[2] for p in parsed[:videos_per_day]]


def validate_duration_profile(raw: str) -> str:
    """Validate video duration profile ('15-20s' default or '10-15s')."""
    val = (raw or "15-20s").strip()
    if val not in DURATION_PROFILES:
        raise ValueError(f"Unsupported duration_profile '{val}': choose one of {', '.join(DURATION_PROFILES)}")
    return val


def validate_enabled_platforms(raw: str | list[str] | tuple[str, ...]) -> list[str]:
    """Validate enabled publishing platforms subset."""
    if isinstance(raw, str):
        tokens = [t.strip().lower() for t in re.split(r"[,+\s]+", raw) if t.strip()]
    elif isinstance(raw, (list, tuple)):
        tokens = [str(t).strip().lower() for t in raw if str(t).strip()]
    else:
        raise ValueError("enabled_platforms must be a list or comma-separated string")

    if "all" in tokens:
        return list(SUPPORTED_PLATFORMS)

    ordered: list[str] = []
    for token in tokens:
        if token not in SUPPORTED_PLATFORMS:
            raise ValueError(
                f"Unsupported platform '{token}': allowed values are {', '.join(SUPPORTED_PLATFORMS)} (or 'all')"
            )
        if token not in ordered:
            ordered.append(token)
    if not ordered:
        raise ValueError("Enable at least one platform (facebook, instagram, or tiktok)")
    return ordered


def validate_cta_text(raw: str) -> str:
    """Validate optional Arabic/plain CTA text rendered subtly above the handle."""
    val = (raw or "").strip()
    if not val or val.lower() in ("none", "off", "disabled"):
        return ""
    if len(val) > 70:
        raise ValueError("CTA text must be 70 characters or fewer so it fits cleanly inside mobile safe margins")
    if any(ch in val for ch in "{}\\\r\n\t"):
        raise ValueError("CTA text cannot contain control characters, braces, backslashes, or line breaks")
    return val


def validate_channel_selector(raw: str, platform: str) -> str:
    """Validate optional channel disambiguation selector (short hash or display handle, never a secret)."""
    val = (raw or "").strip()
    if not val:
        return ""
    if len(val) > 80 or any(ch in val for ch in "\r\n\t"):
        raise ValueError(f"Invalid channel selector for {platform}")
    return val


def build_validated_config(raw: dict) -> dict:
    """Validate a complete non-sensitive user configuration payload."""
    merged = {**DEFAULT_CONFIG, **(raw or {})}
    videos_per_day = validate_videos_per_day(merged["videos_per_day"])
    raw_selectors = merged.get("channel_selectors") or {}
    if not isinstance(raw_selectors, dict):
        raise ValueError("channel_selectors must be a mapping")
    return {
        "schema_version": 1,
        "handle": validate_handle(str(merged.get("handle", ""))),
        "timezone": validate_timezone(str(merged.get("timezone", "UTC"))),
        "videos_per_day": videos_per_day,
        "posting_times": validate_posting_times(merged["posting_times"], videos_per_day),
        "duration_profile": validate_duration_profile(str(merged.get("duration_profile", "15-20s"))),
        "enabled_platforms": validate_enabled_platforms(merged["enabled_platforms"]),
        "cta_text": validate_cta_text(str(merged.get("cta_text", ""))),
        "channel_selectors": {
            p: validate_channel_selector(str(raw_selectors.get(p, "")), p)
            for p in SUPPORTED_PLATFORMS
        },
    }
