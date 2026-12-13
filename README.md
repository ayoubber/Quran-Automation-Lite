<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/banner-light.svg">
    <img src="docs/assets/banner-light.svg" alt="Quran Automation Lite" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/ayoubber/Quran-Automation-Lite/actions/workflows/ci.yml">
    <img src="https://github.com/ayoubber/Quran-Automation-Lite/actions/workflows/ci.yml/badge.svg" alt="CI — Tests & Security">
  </a>
  <a href="https://github.com/ayoubber/Quran-Automation-Lite/releases">
    <img src="https://img.shields.io/github/v/release/ayoubber/Quran-Automation-Lite?include_prereleases&style=flat&color=0F5132" alt="Latest Release">
  </a>
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/license-MIT-475569.svg" alt="MIT License">
  </a>
</p>

<p align="center">
  <a href="https://github.com/ayoubber/Quran-Automation-Lite/generate"><strong>Use this template</strong></a> ·
  <a href="#get-started"><strong>Get Started</strong></a> ·
  <a href="README.ar.md">العربية</a> ·
  <a href="docs/GUIDE_AR.md">الدليل العربي خطوة بخطوة</a> ·
  <a href="docs/QUICKSTART_EN.md">Quick Start (EN)</a>
</p>

---

**Quran Automation Lite** is a free, open-source, zero-server system that generates vertical Quran recitation videos and automatically schedules them to **Facebook Reels**, **Instagram Reels**, and **TikTok** using only **GitHub Actions** and a **free Buffer account**.

No coding. No local Python or FFmpeg installation. No computer left running. No Meta Developers application, Google Cloud, Google Drive, or Google Sheets. **Only one GitHub Secret: `BUFFER_API_KEY`.**

> **Beta Status (`v1.0.0-beta.1`):** All 29 automated tests (Quran integrity, FFmpeg rendering, audio alignment QC, Buffer API client, queue capacity, duplicate prevention, recovery, workflow linting, and secret scanning) and real MP4 video renders pass. Live end-to-end Buffer publishing is currently undergoing community beta validation.

---

## Real Generated Previews

Every frame below was generated directly by Quran Automation Lite (`1080×1920`, `30 fps`, `64%` dark overlay, bundled **Amiri Quran** typography, verbatim **Tanzil Uthmani 1.1** text, verified **CC0** nature photography, and **Sheikh Muhammad Al-Luhaidan** recitation):

<table>
  <tr>
    <td align="center" width="33%">
      <img src="docs/assets/preview-01.jpg" alt="Surah Ar-Rahman 69-71 preview" width="260"><br>
      <sub><b>سورة الرحمن · ٦٩–٧١</b><br>16.8s · 220pt · 6.79:1 contrast · 0.9999 audio match</sub>
    </td>
    <td align="center" width="33%">
      <img src="docs/assets/preview-02.jpg" alt="Surah Al-Mulk 10-11 preview" width="260"><br>
      <sub><b>سورة الملك · ١٠–١١</b><br>17.0s · 220pt · 6.79:1 contrast · 0.9999 audio match</sub>
    </td>
    <td align="center" width="33%">
      <img src="docs/assets/preview-03.jpg" alt="Surah Ya-Sin 37-38 preview" width="260"><br>
      <sub><b>سورة يس · ٣٧–٣٨</b><br>17.3s · 200pt · 11.63:1 contrast · 0.9999 audio match</sub>
    </td>
  </tr>
</table>

---

## Architecture

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/architecture-light.svg">
    <img src="docs/assets/architecture-light.svg" alt="Quran Automation Lite Architecture" width="100%">
  </picture>
</p>

1. **Render Once:** GitHub Actions generates each `15–20s` (or optional `10–15s`) vertical MP4 once using verified Tanzil Uthmani 1.1 text, pinned Al-Luhaidan audio (`muhammad-luhaidan/r1`, Hafs 'an 'Asim), and CC0 nature stills.
2. **Fail-Closed Quality Control:** Every video must pass SHA-256 checks, exact zero-truncation verbatim text verification, FriBidi + HarfBuzz shaping checks, WCAG `≥ 4.5:1` contrast, FFprobe stream validation, full video decode, no leading silence, and `≥ 0.97` audio waveform correlation.
3. **Direct Upload Once (`tus`):** Uploads raw MP4 bytes directly to Buffer's official upload service (`https://uploads.buffer.com/uploads`) — supported natively on the Buffer Free plan with no external file host.
4. **Automatic Multi-Platform Scheduling:** Reuses the exact same Buffer `asset_id` across **Facebook Reels** (Pages), **Instagram Reels** (Business/Creator), and **TikTok** via Buffer's official GraphQL API (`https://api.buffer.com`), strictly enforcing automatic publishing with zero silent fallback to mobile reminders.
5. **Durable Serverless State:** Non-sensitive settings and per-platform scheduling history live on an isolated orphan branch (`qvideo-state`) that survives fresh runners and cache expiration without storing credentials, emails, or raw Buffer account IDs.

---

## Get Started

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/setup-flow-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/setup-flow-light.svg">
    <img src="docs/assets/setup-flow-light.svg" alt="6-Step No-Code Installation Flow" width="100%">
  </picture>
</p>

> Looking for an Arabic guide with every button click explained? See **[الدليل العربي الشامل للمبتدئين (docs/GUIDE_AR.md)](docs/GUIDE_AR.md)**.

### Requirements
- A **Facebook Page** (automatic Reels publishing requires a Page, not a personal profile or group)
- An **Instagram Professional** account (**Business** or **Creator**), linked to a Facebook Page
- A **TikTok** account
- A **free Buffer account** ([buffer.com](https://buffer.com/)) with those 3 channels connected
- A **free GitHub account** ([github.com](https://github.com/))

### Installation Steps (No Code Editing)

1. **Connect channels in Buffer:** Sign in to [Buffer](https://publish.buffer.com/) and connect your Facebook Page, Instagram Professional account, and TikTok account (up to 3 channels on the Free plan). Ensure automatic/direct publishing is enabled (not mobile reminders).
2. **Create a Buffer API Key:** Open **Settings → API** ([publish.buffer.com/settings/api](https://publish.buffer.com/settings/api)), generate a Personal API Key, and enable these 5 scopes:
   `account:read`, `posts:read`, `posts:write`, `assets:read`, `assets:write`.
3. **Create your repository from this template:** Click **[Use this template](https://github.com/ayoubber/Quran-Automation-Lite/generate)**, choose a name (e.g. `my-quran-automation`), select **Private** (recommended), and click **Create repository**.
4. **Add one GitHub Secret:** In your new repository, open **Settings → Secrets and variables → Actions → New repository secret**. Set Name to `BUFFER_API_KEY`, paste your Buffer API key, and click **Add secret**.
5. **Run Setup:** Open the **Actions** tab → **01 — Setup & Health Check** → **Run workflow**. Fill in the form (optional `@handle`, IANA timezone, videos/day, posting times, duration `15-20s` or `10-15s`, enabled platforms, optional Arabic CTA) and run. Publishing stays disabled by default.
6. **Preview a real video:** Run **02 — Generate Preview Video**, then download the MP4 from the run's **Artifacts** section to review typography, audio, and layout.
7. **Activate automatic scheduling:** Run **03 — Activate Automation**, type `ACTIVATE`, and run. From then on, **04 — Daily Autopilot** keeps your Buffer queues replenished automatically.

---

## Included GitHub Actions Workflows

All 6 operational workflows are ready immediately inside every repository created from this template:

| Workflow | Purpose | Permissions |
|---|---|---|
| `01 — Setup & Health Check` | Validates inputs, checks FFmpeg/Quran checksums, verifies Buffer auto-publish compatibility, and saves settings | `contents: write` (`qvideo-state`) |
| `02 — Generate Preview Video` | Renders 1–3 real downloadable QC-verified MP4 previews without calling Buffer | `contents: read` |
| `03 — Activate Automation` | Explicitly activates live scheduling (`ACTIVATE`) and optionally schedules your first batch | `contents: write` (`qvideo-state`) |
| `04 — Daily Autopilot` | Runs twice daily via `schedule` (or manually with optional `dry_run`) to replenish queues | `contents: write` (`qvideo-state`) |
| `05 — Pause / Resume` | Pauses, resumes, or disables scheduling anytime without deleting existing Buffer posts | `contents: write` (`qvideo-state`) |
| `06 — System Status` | Reports saved settings, automation status, and live Buffer queue counts in one summary | `contents: read` |

---

## Quran Accuracy & Visual Safeguards

- **Verbatim Text:** Bundled Tanzil Project Uthmani 1.1 text (`6,236` ayahs, `114` surahs) verified via SHA-256 on every run.
- **No Arbitrary Verse Truncation:** Complete consecutive ayahs are rendered verbatim. Font size steps cleanly from `280pt` down to `120pt`; passages that still exceed safe margins are skipped rather than cutting Quranic words.
- **No Unverified Opening Basmala Drift:** Autonomous catalogs exclude verse 1 openings where unnumbered basmala prefixes require manual review.
- **Pre-Screened Recitation Catalogs:**
  - `15–20s` (default): `269` passages for Sheikh Muhammad Al-Luhaidan (`muhammad-luhaidan/r1`, Hafs 'an 'Asim).
  - `10–15s` (optional): `249` passages.
  - Cross-checked across Tanzil Uthmani 1.1, MP3Quran v4, `its3li/quran-word-timings`, QSU semantic units, QUA `v5.2.0` (`≤ 500 ms` agreement, zero repeats/restarts), and WebRTC VAD pause checks.
- **Accuracy Transparency:** Automated checks are explicitly labeled `human_verified=false` and are never represented as scholarly human certification.
- **Restrained Visual Design:** Static CC0 nature photographs, `64%` dark overlay, `≥ 4.5:1` WCAG contrast, no music, no SFX, no AI voice, and no decorative frames or animations.

---

## Free-Plan Limitations

External services are **not guaranteed to remain free forever** and impose real quotas that Quran Automation Lite respects automatically:

| Service | Free-Tier Limits | System Safeguards |
|---|---|---|
| **Buffer Free Plan** | Up to **3 channels** · Up to **10 scheduled posts per channel** · **1 API key** · **150 req / 15m**, **600 req / 24h**, **1,000 req / 30d per channel** (`3,000 / 30d` for 3 channels) · Videos up to **1 GB** (`100 MB` single tus upload) | Counts **all** live queued posts (including your manual posts) before scheduling · Uploads each ~0.7 MB MP4 **once** and reuses `asset_id` across all 3 platforms (~300–450 API calls/month at 3/day) · Parses `RateLimit` headers & persists cooldown |
| **GitHub Actions Free** | **2,000 minutes/month** on Private repos (unlimited on Public repos) · Scheduled workflows auto-disable after **60 days** of repository inactivity | Static-frame encoding takes ~3–4s/video (~60–150 min/month total) · If paused >60 days, re-enable in one click under **Actions → 04 — Daily Autopilot → Enable workflow** |

---

## Security & Privacy

- **One encrypted secret (`BUFFER_API_KEY`):** Never committed to Git, never exported in artifacts, and redacted automatically from logs and Step Summaries.
- **Safe durable state (`qvideo-state`):** Stores only non-sensitive settings (`handle`, `timezone`, schedule times, optional CTA), Surah/Ayah ledger, UTC timestamps, and irreversible 16-char SHA-256 fingerprints of Buffer post IDs. Persisting tokens, emails, or raw Buffer account/channel/post IDs is blocked programmatically.
- **Private repository recommended:** If you keep your repository **Public**, the `qvideo-state` branch (your handle, schedule, and Surah/Ayah history) and preview artifacts are publicly visible, while secrets and Buffer account metadata remain protected. See [SECURITY.md](SECURITY.md).

---

## Troubleshooting & FAQ

<details>
<summary><b>Setup reports that Facebook or Instagram does not support automatic publishing</b></summary>

- **Facebook:** Automatic Reels publishing requires a **Facebook Page** (not a personal profile or Facebook Group).
- **Instagram:** Automatic Reels publishing requires an **Instagram Professional** account (**Business** or **Creator**) linked to a Facebook Page, with direct auto-publishing enabled in Buffer (not mobile reminders).
- **TikTok:** Enable Direct Post / Automatic publishing in Buffer rather than notification reminders.

</details>

<details>
<summary><b>Setup detected multiple channels on the same platform</b></summary>

Quran Automation Lite never guesses when multiple matching accounts exist. Copy the safe `selector` listed in the Setup summary and re-run **01 — Setup & Health Check** with that selector entered in the matching `facebook_channel`, `instagram_channel`, or `tiktok_channel` field.

</details>

<details>
<summary><b>Buffer returns HTTP 403 during media upload</b></summary>

Your `BUFFER_API_KEY` is missing the `assets:write` scope. Open Buffer **Settings → API**, verify all 5 scopes (`account:read`, `posts:read`, `posts:write`, `assets:read`, `assets:write`), update the `BUFFER_API_KEY` GitHub Secret, and re-run Setup.

</details>

<details>
<summary><b>Does the system touch posts I schedule manually in Buffer?</b></summary>

Never. Existing Buffer posts are read strictly to respect the 10-post Free cap and avoid scheduling collisions. Unrelated posts are never edited or deleted.

</details>

<details>
<summary><b>How are duplicates prevented after a timeout or interrupted run?</b></summary>

`createPost` mutations are never blindly retried after a timeout or 5xx error. The platform slot is persisted as `ambiguous` in `qvideo-state` and reconciled against live Buffer posts by caption hash and timestamp on the next run. All state-writing workflows also share one GitHub Actions concurrency group (`qvideo-automation-lite-state`).

</details>

---

## Contributing & License

- Contributions and beta testing reports are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- Original code, workflows, and documentation are licensed under the **[MIT License](LICENSE)**.
- Third-party assets (`Amiri` — SIL OFL 1.1, `Tanzil Project` — CC BY 3.0, `MP3Quran` terms, `CC0 1.0` nature photography, and verification datasets) are documented in **[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)**.
