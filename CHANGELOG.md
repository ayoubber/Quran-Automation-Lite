# Changelog

All notable changes to **Quran Automation Lite** are documented in this file.

## [1.0.0-beta.1] — Public Beta Pre-Release

### Validation Status
- **Verified locally and in CI:** Full automated test suite (29 tests covering Quran integrity, audio alignment, FFmpeg/libass rendering, FFprobe QC, Buffer GraphQL + tus client mocks, queue-cap enforcement, 5-day replenishment simulation, timeout recovery, rate-limit cooldown, concurrency locking, Git state branch sync, workflow YAML linting, dependency security, and secret scanning) plus 3 real generated 15–20s Quran MP4 renders.
- **Pending community validation:** Live end-to-end Buffer scheduling and social publication on Facebook Reels, Instagram Reels, and TikTok via beta testers.

### Added
- **Zero-Server Architecture:** GitHub Actions + Buffer GraphQL API (`https://api.buffer.com`) + Buffer direct tus upload (`https://uploads.buffer.com/uploads`) requiring only one GitHub Secret (`BUFFER_API_KEY`).
- **Quran Video Rendering Engine:** Vertical `1080×1920`, `30 FPS`, H.264 + AAC MP4 output with 56 verified CC0 nature stills, `64%` dark overlay, bundled `Amiri Quran` & `Amiri` fonts (HarfBuzz/FriBidi verified), configurable handle, optional subtle Arabic CTA, and accurate Surah/Ayah references.
- **Quran Accuracy & Quality Control:**
  - Cryptographically verified Tanzil Uthmani 1.1 text (`6,236` ayahs, `114` surahs).
  - Curated passage catalogs for **Sheikh Muhammad Al-Luhaidan** (`muhammad-luhaidan/r1`, Hafs 'an 'Asim): `269` passages in `15–20s` (default) and `249` passages in `10–15s`.
  - Zero arbitrary verse truncation (adapts typography down to `120pt` or skips cleanly).
  - Post-render FFprobe validation, full video decode check, `≥ 4.5:1` contrast verification, leading-silence check, and `≥ 0.97` audio waveform correlation.
- **Multi-Platform Buffer Publishing:** Render once, upload once, and schedule automatically across **Facebook Reels** (Pages), **Instagram Reels** (Business/Creator), and **TikTok** with strict automatic-publishing checks, 10-post Free-plan cap enforcement, remote reconciliation, ambiguous-mutation duplicate protection, rate-limit cooldowns, and durable `qvideo-state` persistence.
- **6 Ready-to-Use GitHub Actions Workflows:** Setup & Health Check, Generate Preview Video, Activate Automation, Daily Autopilot, Pause / Resume, and System Status.
- **Bilingual Documentation:** Light/dark-mode READMEs (`README.md`, `README.ar.md`), click-by-click Arabic Beginner Guide (`docs/GUIDE_AR.md`), English Quick Start (`docs/QUICKSTART_EN.md`), and YouTube Tutorial Recording Checklist (`docs/YOUTUBE_RECORDING_CHECKLIST.md`).
