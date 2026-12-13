# YouTube Tutorial Screen-Recording Checklist (Arabic)

Use this scene-by-scene production checklist to record a clean, beginner-friendly Arabic YouTube tutorial directly—without preparing extra technical material or risking credential leaks on camera.

---

## Pre-Recording Security & Browser Prep

- [ ] Use a **dedicated Chrome/Edge test profile** (never record while signed into your private production Buffer, Meta, or personal Gmail/Drive accounts).
- [ ] Prepare a dedicated **test Facebook Page**, **test Instagram Professional account**, **test TikTok account**, and **fresh Free Buffer account**.
- [ ] Keep a note file off-screen with the exact copy-paste strings:
  - Secret name: `BUFFER_API_KEY`
  - Example timezone: `Africa/Algiers` (or `Asia/Riyadh`)
  - Example posting times: `09:00,17:00,21:00`
  - Example Arabic CTA: `أعجبك المقطع؟ شاركه ليكون صدقة جارية`
  - Confirmation word: `ACTIVATE`
- [ ] Set browser zoom to **125%** and hide bookmarks bar so mobile viewers can read every button clearly.
- [ ] Remind yourself to **blur or cut out** the 3 seconds when the Buffer API key string is visible on screen (or regenerate/revoke the demo key immediately after filming!).

---

## Scene-by-Scene Recording Flow (~12–15 Minutes)

### Scene 1 — Hook & Real Output Demo (0:00 – 1:15)
- [ ] Play one of the 3 real generated Quran MP4 samples on screen (vertical phone frame or VLC/player).
- [ ] Point out the quality: Uthmani Quran calligraphy (`Amiri Quran`), complete verses, calm static nature background, Sheikh Muhammad Al-Luhaidan recitation, zero music, automatic Surah/Ayah reference, optional CTA, and account handle.
- [ ] State clearly: **100% free tier, zero coding, zero local Python/FFmpeg install, PC does not stay on, works on Facebook Reels + Instagram Reels + TikTok using only GitHub + Buffer.**

### Scene 2 — Architecture Overview (1:15 – 2:15)
- [ ] Show the GitHub repository landing page (`README.ar.md` or `README.md`) and point briefly to the Architecture diagram (`docs/assets/architecture-light.svg` / `architecture-dark.svg`).
- [ ] Explain the 4 pillars: GitHub Actions renders → strict QC checks → uploads once directly to Buffer → publishes automatically to all 3 platforms.

### Scene 3 — Social Accounts Checklist (2:15 – 3:30)
- [ ] Show (or explain with slides/mobile screen) the 3 account requirements:
  1. Facebook must be a **Page** (not personal profile).
  2. Instagram must be **Professional (Business or Creator)** linked to the Page.
  3. TikTok account ready to connect.

### Scene 4 — Buffer Free Account & API Key (3:30 – 5:30)
- [ ] Open `publish.buffer.com` and show the 3 connected channels (Facebook Page, Instagram Business/Creator, TikTok).
- [ ] Briefly note Free plan limits transparently: **3 channels max, 10 queued posts per channel**.
- [ ] Navigate to **Settings → API** (`publish.buffer.com/settings/api`).
- [ ] Click **Create API Key**, name it `Quran Automation Lite`, and show the 5 required scopes checked (`account:read`, `posts:read`, `posts:write`, `assets:read`, `assets:write`).
- [ ] Copy the key (**pause/blur key value on screen!**).

### Scene 5 — GitHub Template & One-Secret Setup (5:30 – 7:30)
- [ ] Open `https://github.com/ayoubber/Quran-Automation-Lite`.
- [ ] Click **`Use this template`** → **`Create a new repository`**.
- [ ] Name the repo, select **`Private`** (explain why Private is recommended & still free with 2,000 mins/month), click **`Create repository`**.
- [ ] Click **`Settings`** → **`Secrets and variables`** → **`Actions`** → **`New repository secret`**.
- [ ] Enter Name: `BUFFER_API_KEY`, paste key, click **`Add secret`**.

### Scene 6 — Run `01 — Setup & Health Check` (7:30 – 9:30)
- [ ] Click **`Actions`** → **`01 — Setup & Health Check`** → **`Run workflow`**.
- [ ] Walk through each input slowly so beginners follow along:
  - `handle`, `timezone`, `videos_per_day`, `posting_times`, `duration_profile` (`15-20s`), `enabled_platforms`, `cta_text`.
- [ ] Run it, wait for green ✅, open the **Step Summary**, and highlight:
  - `🔒 Disabled by default (Safe)`
  - All 3 channels showing `✅ Ready`.

### Scene 7 — Preview Video Download (`02 — Generate Preview Video`) (9:30 – 11:00)
- [ ] Click **`02 — Generate Preview Video`** → **`Run workflow`** (`count: 1`).
- [ ] Open the finished run, scroll to **`Artifacts`**, click to download the ZIP, unzip, and play the real MP4 right on camera!
- [ ] Point out the QC table in the Summary (contrast `≥ 4.5:1`, audio correlation `0.9999`, zero verse truncation).

### Scene 8 — Activate & Live Buffer Proof (`03 — Activate Automation`) (11:00 – 13:00)
- [ ] Click **`03 — Activate Automation`** → **`Run workflow`**.
- [ ] Type `ACTIVATE`, keep `schedule_initial_batch: true`, and run.
- [ ] Open the Step Summary showing videos scheduled across Facebook, Instagram, and TikTok.
- [ ] Switch to Buffer (`publish.buffer.com`) and refresh **`Queue`** for **Facebook**, **Instagram**, and **TikTok** — show the exact same Quran Reel scheduled automatically on all three!

### Scene 9 — Day-2 Control & Honest Caveats (13:00 – 14:30)
- [ ] Briefly show **`05 — Pause / Resume`** and **`06 — System Status`**.
- [ ] Share 3 honest tips before closing:
  1. Never share `BUFFER_API_KEY`.
  2. Reconnect channels in Buffer if Meta/TikTok asks to refresh login after a few months.
  3. Free tiers can change over time; GitHub pauses scheduled workflows after 60 days of inactivity (1 click to re-enable).

---

## Post-Recording Cleanup
- [ ] Revoke or rotate the demo Buffer API key if any portion appeared on screen.
- [ ] Double-check edited footage for accidental flashes of emails, API keys, or personal tabs.
- [ ] Pin `https://github.com/ayoubber/Quran-Automation-Lite` and `docs/GUIDE_AR.md` in the YouTube video description.
