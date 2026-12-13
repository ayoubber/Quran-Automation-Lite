# English Quick Start — Quran Automation Lite

Get your zero-server Quran video automation running in under 10 minutes with zero code editing.

## Prerequisites
1. A **Facebook Page** (Reels auto-publishing requires a Page).
2. An **Instagram Professional** account (Business or Creator), linked to a Facebook Page.
3. A **TikTok** account.
4. A **free Buffer account** ([buffer.com](https://buffer.com/)) with those 3 channels connected and Direct / Automatic publishing enabled.
5. A **free GitHub account** ([github.com](https://github.com/)).

## Setup Steps

1. **Create Your Repository from the Template**
   - Visit `https://github.com/ayoubber/Quran-Automation-Lite`.
   - Click **Use this template** → **Create a new repository**.
   - Choose **Private** (recommended) and click **Create repository**.

2. **Create Your Buffer API Key**
   - Go to `https://publish.buffer.com/settings/api`.
   - Generate a Personal API Key with these 5 scopes enabled:
     `account:read`, `posts:read`, `posts:write`, `assets:read`, `assets:write`.

3. **Add One GitHub Secret**
   - In your repository, go to **Settings → Secrets and variables → Actions → New repository secret**.
   - Name: `BUFFER_API_KEY`
   - Secret: paste your Buffer API key → **Add secret**.

4. **Run `01 — Setup & Health Check`**
   - Open **Actions → 01 — Setup & Health Check → Run workflow**.
   - Enter your optional `@handle`, IANA timezone (e.g. `Africa/Algiers`, `Asia/Riyadh`, `UTC`), videos per day (`1`–`3`), posting times (`09:00,17:00,21:00`), duration (`15-20s` or `10-15s`), enabled platforms, and optional Arabic CTA.
   - Check the workflow Summary and verify every enabled channel shows `✅ Ready`.

5. **Preview Before Going Live (`02 — Generate Preview Video`)**
   - Open **Actions → 02 — Generate Preview Video → Run workflow**.
   - Download the generated MP4 from the **Artifacts** section and inspect it.

6. **Activate Automation (`03 — Activate Automation`)**
   - Open **Actions → 03 — Activate Automation → Run workflow**.
   - Type `ACTIVATE` and run.
   - Open your Buffer queue to confirm the newly scheduled Facebook Reels, Instagram Reels, and TikTok videos.

7. **Monitor or Pause Anytime**
   - Check queue health with **06 — System Status**.
   - Pause or resume anytime with **05 — Pause / Resume** (existing scheduled posts in Buffer are untouched).
