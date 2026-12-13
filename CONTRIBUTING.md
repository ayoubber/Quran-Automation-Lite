# Contributing to Quran Automation Lite

Thank you for helping make authentic Quran video automation accessible to everyone.

## Core Principles (Non-Negotiable)

1. **Quran Accuracy Above Everything:**
   - Never alter characters or diacritics in `assets/text/quran-uthmani.txt` or `assets/text/quran-data.xml`.
   - Never introduce arbitrary word truncation when a verse overflows — fail closed and skip instead.
   - Never add music, sound effects, synthetic AI voice, or LLM-generated religious commentary/tafsir.
   - Never label automated verification checks as human scholarly certification.
2. **Keep It Beginner-Friendly & Zero-Infrastructure:**
   - Do not require local Python, FFmpeg, Docker, VPS servers, Meta Developers apps, or Google Cloud for end users.
   - Keep onboarding to a single GitHub Secret (`BUFFER_API_KEY`).
3. **Preserve Visual Clarity:**
   - Keep the clean static nature portrait (`1080×1920`, `30 FPS`), `64%` dark overlay, `>= 4.5:1` WCAG contrast bound, and bundled `Amiri Quran` / `Amiri` typography.

## Local Development & Testing

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m qvideo doctor
python -m unittest discover -s tests -v
```

Make sure `ffmpeg` and `ffprobe` (compiled with `libass`, `HarfBuzz`, `FriBidi`, `libx264`, and `aac`) are available on `PATH`, or point `QVIDEO_FFMPEG` and `QVIDEO_FFPROBE` to their binaries.

## Pull Request Checklist

- [ ] All unit, QC, workflow YAML, and security tests pass (`python -m unittest discover -s tests -v`).
- [ ] No hardcoded paths, secrets, tokens, emails, or personal account handles.
- [ ] Any new third-party asset has a verified open license documented in `THIRD_PARTY_NOTICES.md`.
- [ ] User-facing changes update both `README.md` and `README.ar.md` (and `docs/GUIDE_AR.md` when onboarding clicks change).
