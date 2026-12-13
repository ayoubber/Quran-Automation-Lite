"""Static-image 1080x1920 Quran video rendering engine with strict typography & contrast QC."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageEnhance, ImageOps, ImageStat

from ..common import (
    AMIRI_QURAN_HASH,
    AMIRI_REGULAR_HASH,
    ASSETS,
    EDITION,
    STYLE_DEFAULTS,
    checked,
    digest,
    log,
    run,
    tool,
)
from ..quality.qc import run_output_qc, validate_mp4_streams
from .scripture import format_arabic_reference, passage_text, scripture
from .sources import fetch_nature_background, fetch_surah_sources, verify_passage_alignment

SIZE = (1080, 1920)
FONT_SIZE_STEPS = (280, 260, 240, 220, 200, 180, 164, 148, 132, 120)


class PassageLayoutOverflowError(ValueError):
    """Raised when a complete Quran passage cannot fit inside the safe area without truncation."""


@lru_cache
def capabilities() -> dict:
    """Verify FFmpeg has required filters (ass, scale, crop, overlay, fps), libx264, and AAC."""
    ff = tool("ffmpeg")
    enc = run([ff, "-hide_banner", "-encoders"]).decode("utf-8", "replace")
    filters = run([ff, "-hide_banner", "-filters"]).decode("utf-8", "replace")
    for required in ("ass", "scale", "crop", "overlay", "fps"):
        if not re.search(rf"\s{required}\s", filters):
            raise ValueError(f"Missing required FFmpeg filter: {required}")
    if not re.search(r"\saac\s", enc):
        raise ValueError("Missing required FFmpeg AAC encoder")
    if not re.search(r"\slibx264\s", enc):
        raise ValueError("Missing required FFmpeg libx264 encoder")

    run(
        [
            ff,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=s=1080x1920:r=30",
            "-frames:v",
            "2",
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-f",
            "null",
            "-",
        ],
        timeout=30,
    )
    return {
        "ffmpeg": run([ff, "-version"]).decode("utf-8", "replace").splitlines()[0],
        "ffprobe": run([tool("ffprobe"), "-version"]).decode("utf-8", "replace").splitlines()[0],
        "logical_cpus": os.cpu_count(),
        "encoder": "libx264",
    }


def white_contrast(base: Image.Image, glyphs: Image.Image) -> float:
    """Conservative WCAG white-to-background contrast bound across all rendered glyph pixels."""
    maxima = [high / 255.0 for _, high in ImageStat.Stat(base, mask=glyphs).extrema]
    linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in maxima]
    luminance = sum(v * w for v, w in zip(linear, (0.2126, 0.7152, 0.0722), strict=True))
    return 1.05 / (0.05 + luminance)


def _validate_ass_text(value: str, label: str) -> None:
    if any(ch in value for ch in "{}\\\r\n"):
        raise ValueError(f"Invalid ASS control characters in {label}")


def render_text_masks(
    text: str,
    reference: str,
    *,
    cta_text: str,
    handle: str,
    size: int,
    tmp: Path,
    style: dict,
) -> tuple[Image.Image, Image.Image | None, dict] | None:
    """Render verified FriBidi + HarfBuzz ASS masks for Quran text, reference, optional CTA, and optional handle."""
    if not text.strip() or not reference.strip():
        raise ValueError("Quran text and Surah reference are required")
    _validate_ass_text(text, "verse text")
    _validate_ass_text(reference, "reference")
    if cta_text:
        _validate_ass_text(cta_text, "CTA text")
    if handle:
        _validate_ass_text(handle, "handle")

    mx = int(style["safe_margin_x"])
    cta_mx = int(style["cta_margin_x"])
    my = int(style["safe_margin_y"])
    has_cta = bool(cta_text.strip())
    has_handle = bool(handle.strip())

    # Vertical anchor positions adapt cleanly depending on whether optional CTA is present.
    verse_y = 820 if has_cta else 870
    ref_y = 1210 if has_cta else 1220
    cta_y = int(style["cta_y"])
    handle_y = int(style["username_y"])

    layers_spec: list[tuple[str, str, int, int, str, int]] = [
        ("Text", "Amiri Quran", size, verse_y, text, mx),
        ("Ref", "Amiri", int(style["ref_size"]), ref_y, reference, mx),
    ]
    if has_cta:
        layers_spec.append(("CTA", "Amiri", int(style["cta_size"]), cta_y, cta_text.strip(), cta_mx))
    if has_handle:
        layers_spec.append(("User", "Amiri", int(style["username_size"]), handle_y, handle.strip(), mx))

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1080\n"
        "PlayResY: 1920\n"
        "WrapStyle: 0\n"
        "[V4+ Styles]\n"
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
        "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,"
        "Alignment,MarginL,MarginR,MarginV,Encoding\n"
    )
    lines = []
    for idx, (key, font, pts, y_pos, content, margin_lr) in enumerate(layers_spec):
        header += (
            f"Style: {key},{font},{pts},&H00FFFFFF,&H00FFFFFF,0,0,0,0,0,0,100,100,0,0,1,0,0,5,"
            f"{margin_lr},{margin_lr},0,1\n"
        )
        lines.append(
            f"Dialogue: 0,0:00:0{idx}.00,0:00:0{idx + 1}.00,{key},,0,0,0,,{{\\pos(540,{y_pos})}}{content}"
        )
    header += "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    (tmp / "overlay.ass").write_text(header + "\n".join(lines), encoding="utf-8")

    fontdir = tmp / "fonts"
    if not fontdir.exists():
        shutil.copytree(ASSETS / "font", fontdir)

    frame_count = len(layers_spec)
    raw, diagnostics = run(
        [
            tool("ffmpeg"),
            "-hide_banner",
            "-nostats",
            "-loglevel",
            "info",
            "-f",
            "lavfi",
            "-i",
            "color=black:s=1080x1920:r=1",
            "-vf",
            "ass=overlay.ass:fontsdir=fonts:shaping=complex",
            "-frames:v",
            str(frame_count),
            "-pix_fmt",
            "gray",
            "-f",
            "rawvideo",
            "-",
        ],
        cwd=tmp,
        with_stderr=True,
    )
    if not (
        b"FriBidi" in diagnostics
        and b"HarfBuzz" in diagnostics
        and (b"AmiriQuran-Regular" in diagnostics or b"AmiriQuran.ttf" in diagnostics)
        and (b"Amiri-Regular" in diagnostics or b"Amiri-Regular.ttf" in diagnostics)
    ):
        raise ValueError("Required FriBidi/HarfBuzz shaping engine or Amiri font selection could not be confirmed")
    if re.search(rb"Glyph .* not found|failed to find any fallback", diagnostics, re.IGNORECASE):
        raise ValueError("Missing font glyph detected in rendered Quran text")

    area = SIZE[0] * SIZE[1]
    if len(raw) != frame_count * area:
        raise ValueError("Incomplete text mask frame count")

    images = {
        spec[0]: Image.frombytes("L", SIZE, raw[i * area : (i + 1) * area])
        for i, spec in enumerate(layers_spec)
    }

    text_box = images["Text"].getbbox()
    ref_box_raw = images["Ref"].getbbox()
    if not text_box or not ref_box_raw:
        return None

    # Safe-zone bounds (clears top notch, side Reels/TikTok UI chrome, and bottom captions bar).
    text_top_limit = max(my, 240)
    text_bottom_limit = 1130 if has_cta else 1170
    if text_box[0] < mx or text_box[2] > 1080 - mx or text_box[1] < text_top_limit or text_box[3] > text_bottom_limit:
        return None
    if ref_box_raw[0] < mx or ref_box_raw[2] > 1080 - mx:
        return None

    # Place Surah/Ayah reference directly below the last verse line with balanced breathing room.
    dy = text_box[3] + 64 - ref_box_raw[1]
    ref_layer = ImageChops.offset(images["Ref"], 0, dy)
    ref_box = ref_layer.getbbox()
    if not ref_box or ref_box[3] > (1310 if has_cta else 1420):
        return None

    cta_layer = None
    cta_box = None
    if has_cta:
        cta_layer = images["CTA"]
        cta_box = cta_layer.getbbox()
        if not cta_box or cta_box[0] < cta_mx or cta_box[2] > 1080 - cta_mx or cta_box[1] < 1315 or cta_box[3] > 1470:
            return None
        if ref_box[3] + 44 >= cta_box[1]:
            return None

    handle_layer = None
    handle_box = None
    if has_handle:
        handle_layer = images["User"]
        handle_box = handle_layer.getbbox()
        if not handle_box or handle_box[0] < mx or handle_box[2] > 1080 - mx or handle_box[3] > 1920 - my:
            return None
        upper_bottom = cta_box[3] + 32 if cta_box else ref_box[3] + 48
        if upper_bottom >= handle_box[1]:
            return None

    primary_mask = ImageChops.lighter(images["Text"], ref_layer)
    if handle_layer is not None:
        primary_mask = ImageChops.lighter(primary_mask, handle_layer)

    return primary_mask, cta_layer, {
        "quran_bbox": text_box,
        "ref_bbox": ref_box,
        "cta_bbox": cta_box,
        "handle_bbox": handle_box,
    }


def compose_still_frame(
    *,
    verse_text: str,
    surah: int,
    first: int,
    last: int,
    bg_path: str | Path,
    bg_hash: str,
    cache_dir: str | Path,
    style: dict | None = None,
) -> tuple[Path, dict]:
    """Composite a 1080x1920 static frame with 64% dark overlay and verified >= 4.5:1 contrast.

    Never truncates Quran text. Steps font size down smoothly from 280 to 120; raises
    PassageLayoutOverflowError if the complete passage does not fit within safe margins.
    """
    checked(ASSETS / "font/AmiriQuran.ttf", AMIRI_QURAN_HASH)
    checked(ASSETS / "font/Amiri-Regular.ttf", AMIRI_REGULAR_HASH)

    st = {**STYLE_DEFAULTS, **(style or {})}
    reference = format_arabic_reference(surah, first, last)
    cta_text = str(st.get("cta_text") or "").strip()
    handle = str(st.get("handle") or "").strip()

    key = json.dumps(["lite-still-v1", verse_text, reference, cta_text, handle, st["overlay"], bg_hash], sort_keys=True)
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    frame_path = cache / f"{hashlib.sha256(key.encode('utf-8')).hexdigest()}.png"

    with tempfile.TemporaryDirectory(dir=cache) as td:
        tmp = Path(td)
        chosen_size = None
        rendered = None
        for pts in FONT_SIZE_STEPS:
            if pts > int(st["text_size"]) or pts < int(st["min_text_size"]):
                continue
            rendered = render_text_masks(
                verse_text,
                reference,
                cta_text=cta_text,
                handle=handle,
                size=pts,
                tmp=tmp,
                style=st,
            )
            if rendered is not None:
                chosen_size = pts
                break
        if rendered is None or chosen_size is None:
            raise PassageLayoutOverflowError(
                f"Complete passage {surah}:{first}-{last} exceeds safe margins even at {st['min_text_size']}pt; "
                "refusing arbitrary Quran text truncation"
            )

        primary_mask, cta_mask, boxes = rendered
        with Image.open(bg_path) as original:
            base = ImageOps.fit(ImageOps.exif_transpose(original).convert("RGB"), SIZE, Image.Resampling.LANCZOS)
        base = ImageEnhance.Brightness(base).enhance(1.0 - float(st["overlay"]))

        combined_mask = ImageChops.lighter(primary_mask, cta_mask) if cta_mask is not None else primary_mask
        min_contrast = white_contrast(base, combined_mask)
        if min_contrast < 4.5:
            raise ValueError(f"Text contrast {min_contrast:.2f}:1 is below WCAG 4.5:1 minimum")

        cta_contrast = None
        if cta_mask is not None:
            cta_alpha = int(st["cta_alpha"])
            cta_contrast = white_contrast(base, cta_mask) * ((cta_alpha / 255.0) ** 2.2)
            if cta_contrast < 4.5:
                raise ValueError(f"CTA contrast {cta_contrast:.2f}:1 is below WCAG 4.5:1 minimum")

        base.paste("white", (0, 0, *SIZE), primary_mask)
        if cta_mask is not None:
            cta_alpha = int(st["cta_alpha"])
            soft_cta = cta_mask.point(lambda p: (p * cta_alpha) // 255)
            base.paste((245, 245, 245), (0, 0, *SIZE), soft_cta)

        tmp_png = tmp / "frame.png"
        base.save(tmp_png, compress_level=1)
        tmp_png.replace(frame_path)

    layout_qc = {
        "text_size": chosen_size,
        "minimum_contrast": round(min_contrast, 2),
        "cta_contrast": round(cta_contrast, 2) if cta_contrast is not None else None,
        "reference": reference,
        "boxes": boxes,
    }
    log("layout_checked", surah=surah, first=first, last=last, text_size=chosen_size, contrast=layout_qc["minimum_contrast"])
    return frame_path, layout_qc


def render_quran_video(
    passage: dict,
    image_info: dict,
    output_path: str | Path,
    *,
    cache_dir: str | Path,
    handle: str = "",
    cta_text: str = "",
    preview_png: str | Path | None = None,
    audio_path_override: str | Path | None = None,
    timing_path_override: str | Path | None = None,
    bg_path_override: str | Path | None = None,
) -> dict:
    """Render, encode, and strictly QC a complete 1080x1920 30fps H.264/AAC Quran recitation MP4."""
    started = time.perf_counter()
    capabilities()

    surah = int(passage["surah"])
    first = int(passage["first"])
    last = int(passage["last"])
    start_ms = int(passage["start_ms"])
    end_ms = int(passage["end_ms"])
    ms = end_ms - start_ms

    if first <= 1:
        raise ValueError("Opening ayah (verse 1) excluded by direct-start Quran accuracy policy")

    chapters, _ = scripture()
    surah_name = chapters[surah]["name"]
    full_verse_text = passage_text(surah, first, last)

    cache = Path(cache_dir)
    if audio_path_override and timing_path_override:
        audio_path = Path(audio_path_override)
        timing_path = Path(timing_path_override)
        audio_url = f"https://cdn.mp3quran.net/audio/{EDITION}/{surah:03d}.mp3"
    else:
        src = fetch_surah_sources(cache, surah)
        audio_path = Path(src["audio"])
        timing_path = Path(src["timing"])
        audio_url = src["audio_url"]

    verify_passage_alignment(audio_path, timing_path, passage)

    if bg_path_override:
        bg_path = Path(bg_path_override)
        bg_hash = digest(bg_path)
    else:
        bg_path, bg_hash = fetch_nature_background(cache, image_info)

    style = {**STYLE_DEFAULTS, "handle": handle.strip(), "cta_text": cta_text.strip()}
    frame_path, layout_qc = compose_still_frame(
        verse_text=full_verse_text,
        surah=surah,
        first=first,
        last=last,
        bg_path=bg_path,
        bg_hash=bg_hash,
        cache_dir=cache / "frames",
        style=style,
    )

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    temp = out.with_name(f".{out.stem}-{uuid.uuid4().hex}.mp4")

    credits = (
        f"{image_info['author']} • {image_info['source']} • {image_info['license']} • "
        f"Tanzil Project https://tanzil.net/ (CC BY 3.0) • MP3Quran • {audio_url}"
    )
    args = [
        tool("ffmpeg"),
        "-hide_banner",
        "-v",
        "error",
        "-y",
        "-filter_complex_threads",
        "2",
        "-framerate",
        "30",
        "-i",
        frame_path,
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        audio_path,
        "-filter_complex",
        (
            "[0:v]format=yuv420p,loop=loop=-1:size=1:start=0,setpts=N/(30*TB)[v];"
            f"[1:a:0]atrim=start={start_ms / 1000}:end={end_ms / 1000},asetpts=PTS-STARTPTS[a]"
        ),
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-map_metadata",
        "-1",
        "-metadata",
        "comment=" + credits,
        "-t",
        str(ms / 1000),
        "-r",
        "30",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-qp",
        "18",
        "-x264-params",
        "ipratio=1",
        "-g",
        "1800",
        "-threads",
        "4",
        temp,
    ]
    try:
        run(args, timeout=300)
        duration = validate_mp4_streams(temp, ms)
        sha = digest(temp)
        nbytes = temp.stat().st_size
        temp.replace(out)
    finally:
        temp.unlink(missing_ok=True)

    media_qc = run_output_qc(
        mp4_path=out,
        passage=passage,
        audio_path=audio_path,
        bg_path=bg_path,
        bg_hash=bg_hash,
        rendered_text=full_verse_text,
    )

    preview_out = ""
    if preview_png:
        pp = Path(preview_png)
        pp.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(frame_path, pp)
        preview_out = str(pp)

    return {
        "output": str(out),
        "preview_png": preview_out,
        "passage_key": passage["passage_key"],
        "surah": surah,
        "surah_name": surah_name,
        "first": first,
        "last": last,
        "verse_text": full_verse_text,
        "complete_passage_untruncated": True,
        "duration_s": round(duration, 3),
        "mp4_sha256": sha,
        "mp4_bytes": nbytes,
        "render_seconds": round(time.perf_counter() - started, 3),
        "image_source": image_info["source"],
        "image_author": image_info["author"],
        "image_license": image_info["license"],
        "image_sha256": bg_hash,
        "audio_source": audio_url,
        "qc": {**media_qc, **layout_qc},
    }
