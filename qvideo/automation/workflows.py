"""High-level workflow orchestrators and sanitized GitHub Step Summary formatters."""

from __future__ import annotations

import os
from pathlib import Path

from ..common import EDITION, RECITER, RECITER_AR, now_iso, redact
from ..publishing.buffer_client import FREE_PLAN_MAX_CHANNELS, FREE_PLAN_MAX_SCHEDULED, BufferClient
from ..rendering.engine import PassageLayoutOverflowError, capabilities, render_quran_video
from ..rendering.scripture import load_catalog, scripture
from ..rendering.sources import load_nature_library
from .config import build_validated_config
from .scheduler import run_replenish_cycle
from .state import StateStore, state_lock


def write_step_summary(markdown: str) -> None:
    """Append sanitized Markdown summary to GITHUB_STEP_SUMMARY when running in GitHub Actions."""
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if not summary_path:
        return
    safe_md = redact(markdown)
    with Path(summary_path).open("a", encoding="utf-8") as handle:
        handle.write(safe_md.rstrip() + "\n\n")


def run_doctor() -> dict:
    """Verify local runtime dependencies, FFmpeg filters, bundled fonts, and verified Quran datasets."""
    caps = capabilities()
    chapters, verses = scripture()
    cat_15_20 = load_catalog("15-20s")
    cat_10_15 = load_catalog("10-15s")
    nature = load_nature_library()
    return {
        "status": "ok",
        "ffmpeg": caps["ffmpeg"],
        "ffprobe": caps["ffprobe"],
        "encoder": caps["encoder"],
        "reciter": RECITER,
        "edition": EDITION,
        "surahs": len(chapters),
        "verses": len(verses),
        "passages_15_20s": len(cat_15_20),
        "passages_10_15s": len(cat_10_15),
        "cc0_nature_backgrounds": len(nature),
    }


def _sanitized_discovery_summary(discovery: dict) -> dict:
    """Strip internal Buffer IDs before displaying or returning channel health reports."""
    resolved_safe = {}
    for platform, ch in (discovery.get("resolved") or {}).items():
        resolved_safe[platform] = {
            "label": ch["label"],
            "selector": ch["fingerprint"],
            "channel_type": ch["type"],
            "auto_publish_ready": not bool(ch["auto_publish_issues"]),
            "issues": ch["auto_publish_issues"],
            "queue_cap": ch["effective_max_scheduled"],
            "is_queue_paused": ch["is_queue_paused"],
        }
    ambiguous_safe = {
        p: [{"label": c["label"], "selector": c["fingerprint"], "type": c["type"]} for c in cands]
        for p, cands in (discovery.get("ambiguous") or {}).items()
    }
    return {
        "organizations_count": discovery["organizations_count"],
        "total_connected_channels": discovery["total_connected_channels"],
        "free_plan_channel_limit": FREE_PLAN_MAX_CHANNELS,
        "free_plan_queue_limit": FREE_PLAN_MAX_SCHEDULED,
        "resolved": resolved_safe,
        "missing": discovery["missing"],
        "ambiguous": ambiguous_safe,
        "incompatible": discovery["incompatible"],
        "multiple_organizations": discovery["multiple_organizations"],
        "rate_limits": discovery.get("rate_limits") or {},
    }


def run_setup(
    *,
    state_dir: str | Path,
    raw_config: dict,
    client: BufferClient | None = None,
    require_buffer: bool = True,
) -> dict:
    """Validate inputs, run system health checks, verify Buffer channels, and save settings (publishing stays OFF)."""
    doctor = run_doctor()
    validated_cfg = build_validated_config(raw_config)

    buf = client or BufferClient()
    buffer_check = None
    ready_to_activate = False
    blocking_issues: list[str] = []

    if buf.api_key:
        discovery = buf.discover_channels(
            enabled_platforms=tuple(validated_cfg["enabled_platforms"]),
            channel_selectors=validated_cfg["channel_selectors"],
        )
        buffer_check = _sanitized_discovery_summary(discovery)
        if discovery["missing"]:
            blocking_issues.append(f"Missing connected channels in Buffer: {', '.join(discovery['missing'])}")
        for p, cands in discovery["ambiguous"].items():
            choices = ", ".join(f"{c['label']} (selector: {c['fingerprint']})" for c in cands)
            blocking_issues.append(f"Multiple {p} channels found — re-run Setup and enter one selector: {choices}")
        for p, issues in discovery["incompatible"].items():
            for iss in issues:
                blocking_issues.append(f"{p}: {iss}")
        if discovery["multiple_organizations"]:
            blocking_issues.append("Enabled channels are split across multiple Buffer organizations")
        ready_to_activate = not blocking_issues
    else:
        if require_buffer:
            blocking_issues.append(
                "GitHub Secret BUFFER_API_KEY is not set yet. Add it in Settings > Secrets and variables > Actions."
            )

    with state_lock(state_dir):
        store = StateStore(state_dir)
        saved_cfg = store.save_config(validated_cfg)
        state = store.load_state()
        state["setup_completed"] = True
        # Publishing remains disabled by default; Setup never enables live posting implicitly.
        store.save_state(state)

    result = {
        "status": "ready" if ready_to_activate else ("ready_offline" if not require_buffer and not blocking_issues else "action_required"),
        "ready_to_activate": ready_to_activate,
        "automation_enabled": bool(state.get("automation_enabled")),
        "config": saved_cfg,
        "doctor": doctor,
        "buffer": buffer_check,
        "blocking_issues": blocking_issues,
    }

    lines = [
        "# 🕌 Quran Automation Lite — Setup & Health Check",
        "",
        f"- **Status:** {'✅ Ready for Preview & Activation' if ready_to_activate else '⚠️ Action Required'}",
        f"- **Publishing State:** {'🟢 Active' if state.get('automation_enabled') else '🔒 Disabled by default (Safe)'}",
        f"- **Handle:** `{saved_cfg['handle'] or '(none)'}`",
        f"- **Timezone:** `{saved_cfg['timezone']}`",
        f"- **Schedule:** `{saved_cfg['videos_per_day']}` video(s)/day at `{', '.join(saved_cfg['posting_times'])}`",
        f"- **Duration Profile:** `{saved_cfg['duration_profile']}` ({doctor['passages_15_20s'] if saved_cfg['duration_profile'] == '15-20s' else doctor['passages_10_15s']} verified passages)",
        f"- **Platforms:** `{', '.join(saved_cfg['enabled_platforms'])}`",
        f"- **Arabic CTA:** `{saved_cfg['cta_text'] or '(none)'}`",
        "",
        "## Core Engine & Quran Integrity",
        f"- ✅ Tanzil Uthmani 1.1 verified (`{doctor['surahs']}` surahs, `{doctor['verses']}` ayahs)",
        f"- ✅ Reciter: **{RECITER}** ({RECITER_AR})",
        f"- ✅ CC0 Nature Backgrounds: `{doctor['cc0_nature_backgrounds']}` verified photos",
        f"- ✅ FFmpeg: `{doctor['ffmpeg']}`",
        "",
    ]
    if buffer_check:
        lines.append("## Buffer Channels")
        lines.append("| Platform | Channel | Type | Auto-Publish | Queue Cap |")
        lines.append("|---|---|---|---|---|")
        for p, info in buffer_check["resolved"].items():
            badge = "✅ Ready" if info["auto_publish_ready"] else "❌ Blocked"
            lines.append(f"| `{p}` | `{info['label']}` (`{info['selector']}`) | `{info['channel_type'] or 'unknown'}` | {badge} | {info['queue_cap']} |")
        lines.append("")
    if blocking_issues:
        lines.append("## ⚠️ Items to Fix Before Activating")
        for iss in blocking_issues:
            lines.append(f"- {iss}")
        lines.append("")
    else:
        lines.extend(
            [
                "## Next Steps (الخطوات التالية)",
                "1. Run **02 — Generate Preview Video** to download and watch a real Quran video.",
                "2. When you are happy with the preview, run **03 — Activate Automation**.",
            ]
        )
    write_step_summary("\n".join(lines))
    return result


def run_preview(
    *,
    state_dir: str | Path,
    cache_dir: str | Path,
    output_dir: str | Path,
    count: int = 1,
    passage_index: int = 0,
    handle_override: str | None = None,
    cta_override: str | None = None,
    duration_override: str | None = None,
    render_fn=render_quran_video,
) -> dict:
    """Render 1-3 real QC-verified Quran preview MP4 videos without touching Buffer or publishing state."""
    count = max(1, min(3, int(count)))
    store = StateStore(state_dir)
    cfg = store.load_config()

    merged = dict(cfg)
    if handle_override is not None and handle_override.strip():
        merged["handle"] = handle_override
    if cta_override is not None and cta_override.strip():
        merged["cta_text"] = cta_override
    if duration_override is not None and duration_override.strip():
        merged["duration_profile"] = duration_override
    validated = build_validated_config(merged)

    catalog = load_catalog(validated["duration_profile"])
    nature_lib = load_nature_library()
    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    rendered_items: list[dict] = []
    start_idx = max(0, int(passage_index)) % len(catalog)
    checked_count = 0
    cursor = start_idx

    while len(rendered_items) < count and checked_count < len(catalog):
        passage = catalog[cursor % len(catalog)]
        image_info = nature_lib[(cursor + len(rendered_items)) % len(nature_lib)]
        cursor += 1
        checked_count += 1

        idx_num = len(rendered_items) + 1
        mp4_path = out_root / f"preview-{idx_num:02d}-s{passage['surah']:03d}-a{passage['first']}-{passage['last']}.mp4"
        png_path = out_root / f"preview-{idx_num:02d}-s{passage['surah']:03d}-a{passage['first']}-{passage['last']}.png"
        try:
            res = render_fn(
                passage,
                image_info,
                mp4_path,
                cache_dir=cache_dir,
                handle=validated["handle"],
                cta_text=validated["cta_text"],
                preview_png=png_path,
            )
            rendered_items.append(res)
        except PassageLayoutOverflowError:
            continue

    if not rendered_items:
        raise RuntimeError("Could not render a preview video within safe margins")

    lines = [
        "# 🎬 Quran Automation Lite — Preview Video Ready",
        "",
        f"- **Generated:** `{len(rendered_items)}` video(s) (not published — safe preview only)",
        f"- **Duration Profile:** `{validated['duration_profile']}`",
        f"- **Handle:** `{validated['handle'] or '(none)'}`",
        f"- **Arabic CTA:** `{validated['cta_text'] or '(none)'}`",
        "",
        "| # | Surah & Ayahs | Duration | Size | Font Size | Contrast | Audio Match |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, item in enumerate(rendered_items, 1):
        qc = item["qc"]
        ref = f"سورة {item['surah_name']} ({item['first']})" if item["first"] == item["last"] else f"سورة {item['surah_name']} ({item['first']}–{item['last']})"
        lines.append(
            f"| {i} | {ref} | `{item['duration_s']}s` | `{item['mp4_bytes'] // 1024} KB` | "
            f"`{qc['text_size']}pt` | `{qc['minimum_contrast']}:1` | `{qc['audio_correlation']}` |"
        )
    lines.extend(
        [
            "",
            "⬇️ **Download your preview MP4 from the `Artifacts` section below this run summary.**",
            "When ready to start automatic scheduling, run **03 — Activate Automation**.",
        ]
    )
    write_step_summary("\n".join(lines))
    return {"status": "ok", "count": len(rendered_items), "videos": rendered_items}


def run_activate(
    *,
    state_dir: str | Path,
    cache_dir: str | Path,
    confirmation: str,
    schedule_initial_batch: bool = True,
    initial_max_videos: int = 3,
    client: BufferClient | None = None,
    render_fn=render_quran_video,
) -> dict:
    """Explicitly activate automatic publishing after verifying setup and live Buffer channels."""
    if (confirmation or "").strip().upper() != "ACTIVATE":
        raise ValueError("Confirmation text must be exactly 'ACTIVATE' to enable live automatic publishing")

    store = StateStore(state_dir)
    cfg = store.load_config()
    buf = client or BufferClient()
    discovery = buf.discover_channels(
        enabled_platforms=tuple(cfg["enabled_platforms"]),
        channel_selectors=cfg.get("channel_selectors"),
    )
    if discovery["missing"] or discovery["ambiguous"] or discovery["incompatible"] or discovery["multiple_organizations"]:
        raise ValueError(
            "Cannot activate automation: Buffer channel check failed. Run '01 — Setup & Health Check' to inspect and fix."
        )

    with state_lock(state_dir):
        state = store.load_state()
        if not state.get("setup_completed"):
            raise ValueError("Run '01 — Setup & Health Check' before activating automation")
        state["automation_enabled"] = True
        state["paused"] = False
        state["activated_at"] = now_iso()
        state["paused_at"] = ""
        store.save_state(state)

    initial_run = None
    if schedule_initial_batch:
        initial_run = run_replenish_cycle(
            state_dir=state_dir,
            cache_dir=cache_dir,
            client=buf,
            dry_run=False,
            max_videos=max(1, min(4, int(initial_max_videos))),
            render_fn=render_fn,
        )

    lines = [
        "# 🚀 Quran Automation Lite — Automation Activated",
        "",
        "- **Status:** 🟢 **ACTIVE** (Daily Autopilot will now automatically replenish your Buffer queues)",
        f"- **Platforms:** `{', '.join(cfg['enabled_platforms'])}`",
        f"- **Schedule:** `{cfg['videos_per_day']}` video(s)/day at `{', '.join(cfg['posting_times'])}` (`{cfg['timezone']}`)",
    ]
    if initial_run:
        lines.append(f"- **Initial Replenishment:** `{initial_run['scheduled_videos']}` video(s) scheduled (`status={initial_run['status']}`)")
    lines.extend(["", "Open your Buffer dashboard to view your newly scheduled Reels & TikTok videos."])
    write_step_summary("\n".join(lines))
    return {
        "status": "activated",
        "automation_enabled": True,
        "channels": _sanitized_discovery_summary(discovery),
        "initial_run": initial_run,
    }


def run_autopilot(
    *,
    state_dir: str | Path,
    cache_dir: str | Path,
    dry_run: bool = False,
    max_videos: int = 4,
    client: BufferClient | None = None,
    render_fn=render_quran_video,
) -> dict:
    """Execute one bounded Daily Autopilot replenishment cycle and write a concise summary."""
    res = run_replenish_cycle(
        state_dir=state_dir,
        cache_dir=cache_dir,
        client=client,
        dry_run=dry_run,
        max_videos=max_videos,
        render_fn=render_fn,
    )
    lines = [
        "# 🤖 Quran Automation Lite — Daily Autopilot",
        "",
        f"- **Mode:** `{'Dry Run' if dry_run else 'Live Scheduling'}`",
        f"- **Outcome:** `{res['status']}`",
        f"- **Videos Scheduled This Run:** `{res.get('scheduled_videos', 0)}`",
    ]
    if res.get("reason"):
        lines.append(f"- **Note:** {res['reason']}")
    if res.get("cooldown_until"):
        lines.append(f"- **Rate-Limit Cooldown Until:** `{res['cooldown_until']}`")
    if res.get("reconciliation"):
        lines.extend(["", "## Queue Status (Before Scheduling)", "| Platform | Live Scheduled | Free Cap | Reconciled |", "|---|---|---|---|"])
        for p, info in res["reconciliation"].items():
            lines.append(f"| `{p}` | `{info['live_scheduled']}` | `{info['queue_cap']}` | `{info['reconciled']}` |")
    if res.get("items"):
        lines.extend(["", "## Scheduled Videos", "| Passage | Surah | Slot (Local) | Platforms |", "|---|---|---|---|"])
        for it in res["items"]:
            plats = it["platforms"]
            p_str = ", ".join(f"{k}:{v}" for k, v in plats.items()) if isinstance(plats, dict) else ", ".join(plats)
            lines.append(f"| `{it['passage_key']}` | {it['surah_name']} | `{it['slot_local']}` | `{p_str}` |")
    if res.get("failures"):
        lines.extend(["", "## ⚠️ Per-Item Errors (Saved for Safe Recovery)"])
        for err in res["failures"]:
            lines.append(f"- `{err.get('passage_key', 'unknown')}` ({err.get('platform') or err.get('stage', 'error')}): {err.get('error')}")
    write_step_summary("\n".join(lines))
    return res


def run_pause_resume(*, state_dir: str | Path, action: str) -> dict:
    """Pause, resume, or disable automation safely without deleting existing scheduled Buffer posts."""
    act = (action or "").strip().lower()
    if act not in ("pause", "resume", "disable"):
        raise ValueError("action must be 'pause', 'resume', or 'disable'")
    with state_lock(state_dir):
        store = StateStore(state_dir)
        state = store.load_state()
        if act == "pause":
            state["paused"] = True
            state["paused_at"] = now_iso()
        elif act == "resume":
            if not state.get("automation_enabled"):
                raise ValueError("Automation has not been activated yet. Run '03 — Activate Automation' first.")
            state["paused"] = False
            state["paused_at"] = ""
        else:
            state["automation_enabled"] = False
            state["paused"] = True
            state["paused_at"] = now_iso()
        saved = store.save_state(state)

    badge = {"pause": "⏸️ Paused", "resume": "▶️ Resumed (Active)", "disable": "🛑 Disabled"}[act]
    write_step_summary(
        "\n".join(
            [
                "# ⏯️ Quran Automation Lite — Pause / Resume",
                "",
                f"- **Action:** {badge}",
                f"- **Automation Enabled:** `{saved['automation_enabled']}`",
                f"- **Paused:** `{saved['paused']}`",
                "",
                "_Note: Existing posts already scheduled inside Buffer are never modified or deleted._",
            ]
        )
    )
    return {"status": "ok", "action": act, "automation_enabled": saved["automation_enabled"], "paused": saved["paused"]}


def run_status(*, state_dir: str | Path, client: BufferClient | None = None) -> dict:
    """Inspect local durable state and live Buffer queue health (read-only)."""
    store = StateStore(state_dir)
    cfg = store.load_config()
    state = store.load_state()

    counts_by_platform: dict[str, dict[str, int]] = {}
    for rec in state.get("records", []):
        for p, entry in (rec.get("platforms") or {}).items():
            bucket = counts_by_platform.setdefault(p, {})
            st = entry.get("status", "unknown")
            bucket[st] = bucket.get(st, 0) + 1

    buf = client or BufferClient()
    live_buffer = None
    live_error = ""
    if buf.api_key:
        try:
            discovery = buf.discover_channels(
                enabled_platforms=tuple(cfg["enabled_platforms"]),
                channel_selectors=cfg.get("channel_selectors"),
            )
            live_buffer = _sanitized_discovery_summary(discovery)
            live_queues = {}
            for p, ch in discovery["resolved"].items():
                posts = buf.list_channel_posts(ch["organization_id"], ch["channel_id"], statuses=("scheduled", "error"), limit=50)
                live_queues[p] = {
                    "scheduled": sum(1 for x in posts if (x.get("status") or "").lower() == "scheduled"),
                    "error": sum(1 for x in posts if (x.get("status") or "").lower() == "error"),
                    "cap": ch["effective_max_scheduled"],
                }
            live_buffer["queues"] = live_queues
        except Exception as exc:  # noqa: BLE001
            live_error = redact(exc)

    status_label = (
        "🟢 ACTIVE"
        if state.get("automation_enabled") and not state.get("paused")
        else ("⏸️ PAUSED" if state.get("automation_enabled") else "🔒 DISABLED (Not Activated)")
    )
    lines = [
        "# 📊 Quran Automation Lite — System Status",
        "",
        f"- **Automation:** {status_label}",
        f"- **Setup Completed:** `{'Yes' if state.get('setup_completed') else 'No'}`",
        f"- **Handle:** `{cfg['handle'] or '(none)'}`",
        f"- **Schedule:** `{cfg['videos_per_day']}` video(s)/day at `{', '.join(cfg['posting_times'])}` (`{cfg['timezone']}`)",
        f"- **Duration Profile:** `{cfg['duration_profile']}`",
        f"- **Enabled Platforms:** `{', '.join(cfg['enabled_platforms'])}`",
        f"- **Catalog Cycle:** `{state.get('cycle', 1)}` | **Total Tracked Videos:** `{len(state.get('records', []))}`",
        f"- **Last Run:** `{state.get('last_run_at') or 'Never'}` (`{state.get('last_run_status')}`)",
    ]
    if state.get("rate_limit_cooldown_until"):
        lines.append(f"- **Rate-Limit Cooldown Until:** `{state['rate_limit_cooldown_until']}`")
    if live_buffer and live_buffer.get("queues"):
        lines.extend(["", "## Live Buffer Queue", "| Platform | Scheduled / Cap | Buffer Errors | Auto-Publish |", "|---|---|---|---|"])
        for p, q in live_buffer["queues"].items():
            ok = live_buffer["resolved"].get(p, {}).get("auto_publish_ready", False)
            lines.append(f"| `{p}` | `{q['scheduled']} / {q['cap']}` | `{q['error']}` | `{'✅ Ready' if ok else '⚠️ Issue'}` |")
    if live_error:
        lines.append(f"\n> ⚠️ Buffer check warning: {live_error}")
    write_step_summary("\n".join(lines))

    return {
        "status": "ok",
        "automation_enabled": bool(state.get("automation_enabled")),
        "paused": bool(state.get("paused")),
        "setup_completed": bool(state.get("setup_completed")),
        "config": cfg,
        "last_run_at": state.get("last_run_at", ""),
        "last_run_status": state.get("last_run_status", ""),
        "rate_limit_cooldown_until": state.get("rate_limit_cooldown_until", ""),
        "cycle": state.get("cycle", 1),
        "tracked_videos": len(state.get("records", [])),
        "counts_by_platform": counts_by_platform,
        "live_buffer": live_buffer,
        "live_error": live_error,
    }
