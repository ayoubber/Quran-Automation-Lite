# Public Release & Beta Validation Checklist (`v1.0.0-beta.1`)

## Repository Settings

- **Repository:** `ayoubber/Quran-Automation-Lite`
- **Description:**
  > Free and open-source Quran video automation for Facebook, Instagram and TikTok using GitHub Actions and Buffer.
- **Topics:**
  `quran`, `quran-automation`, `islam`, `sadaqah-jariyah`, `automation`, `github-actions`, `buffer`, `python`, `ffmpeg`, `reels`, `tiktok`, `instagram`, `facebook`, `open-source`
- **Template Repository:** Enabled (`Settings → General → Template repository`)

---

## Pre-Release Verification Status

- [x] Independent Git repository with sanitized history (zero private credentials, handles, or paths).
- [x] All bundled & externally fetched licenses audited and documented (`LICENSE`, `THIRD_PARTY_NOTICES.md`).
- [x] All 29 automated tests (Quran integrity, alignment, rendering, FFprobe QC, Buffer mocks, queue-cap, duplicate prevention, recovery, rate-limit, concurrency, workflow YAML lint, secret scan) passing.
- [x] OSV dependency vulnerability scan clean (0 vulnerabilities across all 8 pinned packages).
- [x] 3 real 15–20s Quran MP4 videos generated and verified with FFprobe + visual inspection.
- [ ] **Community Beta End-to-End Validation (Pending):**
  1. Beta tester creates a repository via **Use this template**.
  2. Connects a Facebook Page, Instagram Professional account, and TikTok account to a Free Buffer account and adds `BUFFER_API_KEY`.
  3. Runs `01 — Setup & Health Check` → `02 — Generate Preview Video` → `03 — Activate Automation`.
  4. Confirms direct tus video upload, scheduled posts in Buffer Queue, live automatic publication on all 3 platforms, and cross-run `qvideo-state` reconciliation via `04 — Daily Autopilot`.
