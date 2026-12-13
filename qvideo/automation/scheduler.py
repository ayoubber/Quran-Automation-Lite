"""Timezone-aware slot scheduling, remote Buffer reconciliation, and safe multi-platform replenishment."""

from __future__ import annotations

import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from ..common import digest_text, iso_utc, log, now_iso, now_utc, redact, short_hash
from ..publishing.buffer_client import (
    FREE_PLAN_MAX_SCHEDULED,
    BufferAmbiguousMutationError,
    BufferClient,
    BufferRateLimitError,
    cooldown_until_iso,
)
from ..publishing.captions import build_caption
from ..rendering.engine import PassageLayoutOverflowError, render_quran_video
from ..rendering.scripture import load_catalog
from ..rendering.sources import load_nature_library
from .state import StateStore, state_lock

SLOT_COLLISION_WINDOW_SECONDS = 300
MIN_LEAD_MINUTES = 20


def _parse_iso(ts: str) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


def _has_slot_collision(candidate_utc: datetime, occupied_dts: list[datetime]) -> bool:
    for other in occupied_dts:
        if abs((candidate_utc - other).total_seconds()) < SLOT_COLLISION_WINDOW_SECONDS:
            return True
    return False


def allocate_future_slots(
    *,
    timezone_name: str,
    posting_times: list[str],
    count: int,
    occupied_utc_isos: set[str] | list[str] = (),
    now_dt: datetime | None = None,
) -> list[dict[str, str]]:
    """Allocate upcoming timezone-aware posting slots without colliding with existing Buffer posts."""
    if count <= 0:
        return []
    tz = ZoneInfo(timezone_name)
    now_val = (now_dt or now_utc()).astimezone(UTC)
    min_dt = now_val + timedelta(minutes=MIN_LEAD_MINUTES)

    occupied_dts = [dt for ts in occupied_utc_isos if (dt := _parse_iso(ts)) is not None]
    local_day = min_dt.astimezone(tz).date()
    allocated: list[dict[str, str]] = []

    for _ in range(90):
        for hhmm in posting_times:
            hour, minute = map(int, hhmm.split(":"))
            local_dt = datetime(local_day.year, local_day.month, local_day.day, hour, minute, tzinfo=tz)
            utc_dt = local_dt.astimezone(UTC)
            if utc_dt < min_dt:
                continue
            if _has_slot_collision(utc_dt, occupied_dts):
                continue
            occupied_dts.append(utc_dt)
            allocated.append(
                {
                    "slot_utc": utc_dt.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                    "slot_local": local_dt.isoformat(timespec="minutes"),
                }
            )
            if len(allocated) >= count:
                return allocated
        local_day += timedelta(days=1)
    raise RuntimeError("Unable to allocate enough open future posting slots within 90 days")


def reconcile_platform_records(
    state: dict,
    *,
    platform: str,
    remote_posts: list[dict],
) -> dict:
    """Reconcile durable local records against live Buffer posts without ever touching unrelated user posts."""
    by_hash: dict[str, dict] = {}
    for post in remote_posts:
        pid = post.get("id")
        if pid:
            by_hash[short_hash(pid)] = post

    updated = 0
    resolved_ambiguous = 0
    for rec in state["records"]:
        p_entry = (rec.get("platforms") or {}).get(platform)
        if not p_entry:
            continue
        if p_entry.get("status") not in ("uploading", "ambiguous", "scheduled", "sending"):
            continue

        matched = by_hash.get(p_entry.get("post_id_hash", "")) if p_entry.get("post_id_hash") else None
        if matched is None:
            # Recover ambiguous createPost outcomes by matching exact caption SHA-256 and scheduled timestamp.
            target_cap_sha = p_entry.get("caption_sha256", "")
            target_slot = iso_utc(p_entry.get("slot_utc", ""))
            for cand in remote_posts:
                cand_sha = digest_text((cand.get("text") or "").strip())
                cand_due = iso_utc(cand.get("dueAt") or "")
                if target_cap_sha and cand_sha == target_cap_sha and (not target_slot or not cand_due or cand_due == target_slot):
                    matched = cand
                    break

        if matched is None:
            continue

        remote_status = (matched.get("status") or "").lower()
        if remote_status not in ("draft", "scheduled", "sending", "sent", "error"):
            continue

        prev_status = p_entry.get("status")
        new_hash = short_hash(matched["id"])
        err_msg = redact((matched.get("error") or {}).get("message") or "")
        if remote_status != prev_status or new_hash != p_entry.get("post_id_hash") or err_msg != p_entry.get("last_error", ""):
            p_entry["status"] = remote_status
            p_entry["post_id_hash"] = new_hash
            p_entry["last_error"] = err_msg
            p_entry["updated_at"] = now_iso()
            updated += 1
            if prev_status in ("ambiguous", "uploading"):
                resolved_ambiguous += 1

    live_scheduled = [p for p in remote_posts if (p.get("status") or "").lower() == "scheduled"]
    occupied_slots = {iso_utc(p["dueAt"]) for p in live_scheduled if p.get("dueAt")}
    remote_caption_hashes = {digest_text((p.get("text") or "").strip()) for p in remote_posts if p.get("text")}
    return {
        "reconciled": updated,
        "resolved_ambiguous": resolved_ambiguous,
        "live_scheduled_count": len(live_scheduled),
        "occupied_slots": occupied_slots,
        "remote_caption_hashes": remote_caption_hashes,
        "remote_total_checked": len(remote_posts),
    }


def select_next_passage(catalog: tuple[dict, ...], state: dict, *, skipped_keys: set[str]) -> tuple[dict, int]:
    """Select the next unused verified passage, rotating cleanly to the next cycle only after full traversal."""
    cycle = max(1, int(state.get("cycle", 1)))

    # Never duplicate any passage that is currently scheduled, sending, uploading, or ambiguous on any platform.
    active_keys: set[str] = set()
    used_in_cycle: set[str] = set()
    for rec in state.get("records", []):
        pkey = rec.get("passage_key", "")
        if not pkey:
            continue
        if int(rec.get("cycle", 1)) == cycle:
            used_in_cycle.add(pkey)
        for p_entry in (rec.get("platforms") or {}).values():
            if p_entry.get("status") in ("uploading", "ambiguous", "scheduled", "sending"):
                active_keys.add(pkey)

    for passage in catalog:
        pkey = passage["passage_key"]
        if pkey not in used_in_cycle and pkey not in active_keys and pkey not in skipped_keys:
            return passage, cycle

    # All passages in this cycle were used: advance cleanly to next cycle while still skipping active/overflow passages.
    next_cycle = cycle + 1
    for passage in catalog:
        pkey = passage["passage_key"]
        if pkey not in active_keys and pkey not in skipped_keys:
            return passage, next_cycle

    raise RuntimeError("No eligible unused Quran passage available right now")


def run_replenish_cycle(
    *,
    state_dir: str | Path,
    cache_dir: str | Path,
    client: BufferClient | None = None,
    dry_run: bool = False,
    max_videos: int = 4,
    now_dt: datetime | None = None,
    render_fn=render_quran_video,
) -> dict:
    """Reconcile Buffer queues, render once per video, upload once, and replenish enabled platforms safely."""
    store = StateStore(state_dir)
    current_dt = (now_dt or now_utc()).astimezone(UTC)

    with state_lock(state_dir):
        cfg = store.load_config()
        state = store.load_state()

        if not dry_run:
            if not state.get("automation_enabled"):
                return {
                    "status": "skipped_disabled",
                    "reason": "Automation is disabled by default. Run '03 — Activate Automation' when ready.",
                    "scheduled_videos": 0,
                }
            if state.get("paused"):
                return {
                    "status": "skipped_paused",
                    "reason": "Automation is currently paused. Run '05 — Pause / Resume' to resume.",
                    "scheduled_videos": 0,
                }

        cooldown_dt = _parse_iso(state.get("rate_limit_cooldown_until", ""))
        if cooldown_dt and cooldown_dt > current_dt:
            return {
                "status": "rate_limit_cooldown",
                "cooldown_until": state["rate_limit_cooldown_until"],
                "scheduled_videos": 0,
            }

        buf = client or BufferClient()
        enabled = tuple(cfg["enabled_platforms"])
        discovery = buf.discover_channels(
            enabled_platforms=enabled,
            channel_selectors=cfg.get("channel_selectors"),
        )
        if discovery["missing"] or discovery["ambiguous"] or discovery["incompatible"]:
            raise ValueError(
                f"Buffer channel verification blocked publishing: "
                f"missing={discovery['missing']}, "
                f"ambiguous={list(discovery['ambiguous'].keys())}, "
                f"incompatible={discovery['incompatible']}"
            )
        if discovery["multiple_organizations"]:
            raise ValueError(
                "Enabled Buffer channels belong to different organizations; connect them inside one Buffer organization "
                "so a single uploaded video can be reused across platforms."
            )
        org_id = discovery["shared_organization_id"]
        resolved = discovery["resolved"]

        # Step 1: Reconcile every enabled platform against live Buffer posts BEFORE doing any writes.
        reconcile_summary: dict[str, dict] = {}
        available_by_platform: dict[str, int] = {}
        all_occupied_slots: set[str] = set()
        remote_caption_hashes_by_platform: dict[str, set[str]] = {}
        ambiguous_blocks: dict[str, int] = {}

        for platform in enabled:
            ch = resolved[platform]
            remote_posts = buf.list_channel_posts(org_id, ch["channel_id"], limit=100)
            rec_info = reconcile_platform_records(state, platform=platform, remote_posts=remote_posts)
            reconcile_summary[platform] = {
                "reconciled": rec_info["reconciled"],
                "resolved_ambiguous": rec_info["resolved_ambiguous"],
                "live_scheduled": rec_info["live_scheduled_count"],
                "queue_cap": ch["effective_max_scheduled"],
            }
            all_occupied_slots.update(rec_info["occupied_slots"])
            remote_caption_hashes_by_platform[platform] = rec_info["remote_caption_hashes"]

            # Count any unresolved ambiguous/uploading entries conservatively against queue capacity
            # so we NEVER exceed the 10-post Free-plan cap or double-schedule during transient errors.
            unresolved_ambig = sum(
                1
                for r in state["records"]
                if (r.get("platforms") or {}).get(platform, {}).get("status") in ("ambiguous", "uploading")
            )
            ambiguous_blocks[platform] = unresolved_ambig
            cap = min(int(ch["effective_max_scheduled"]), FREE_PLAN_MAX_SCHEDULED)
            available_by_platform[platform] = max(0, cap - rec_info["live_scheduled_count"] - unresolved_ambig)

        # Also protect any local scheduled timestamps across all platforms from collisions.
        for rec in state["records"]:
            for p_entry in (rec.get("platforms") or {}).values():
                if p_entry.get("status") in ("scheduled", "ambiguous", "uploading") and p_entry.get("slot_utc"):
                    all_occupied_slots.add(iso_utc(p_entry["slot_utc"]))

        if not dry_run:
            store.save_state(state)

        max_needed = max(available_by_platform.values(), default=0)
        videos_to_produce = min(max_needed, max(0, int(max_videos)))
        if videos_to_produce == 0:
            state["last_run_at"] = now_iso()
            state["last_run_status"] = "queue_full"
            state["consecutive_errors"] = 0
            if not dry_run:
                store.save_state(state)
            return {
                "status": "queue_full",
                "dry_run": dry_run,
                "scheduled_videos": 0,
                "reconciliation": reconcile_summary,
                "available_by_platform": available_by_platform,
                "rate_limits": buf.last_rate_limits,
            }

        planned_slots = allocate_future_slots(
            timezone_name=cfg["timezone"],
            posting_times=cfg["posting_times"],
            count=videos_to_produce,
            occupied_utc_isos=all_occupied_slots,
            now_dt=current_dt,
        )

        catalog = load_catalog(cfg["duration_profile"])
        nature_lib = load_nature_library()
        skipped_keys: set[str] = set()
        results: list[dict] = []
        failures: list[dict] = []
        rate_limited = False

        with tempfile.TemporaryDirectory(prefix="qvideo-run-") as tmp_dir:
            tmp_root = Path(tmp_dir)
            for slot in planned_slots:
                target_platforms = [p for p in enabled if available_by_platform.get(p, 0) > 0]
                if not target_platforms:
                    break

                is_low, wait_s = buf.rate_limit_exhausted(reserve=5)
                if is_low:
                    state["rate_limit_cooldown_until"] = cooldown_until_iso(wait_s, now_dt=current_dt)
                    rate_limited = True
                    break

                # Pick a verified passage that fits cleanly without truncating a single word.
                rendered = None
                selected_passage = None
                selected_cycle = state.get("cycle", 1)
                selected_image = None

                for _attempt in range(min(len(catalog), 25)):
                    passage, next_cycle = select_next_passage(catalog, state, skipped_keys=skipped_keys)
                    image_idx = int(state.get("image_cursor", 0)) % len(nature_lib)
                    image_info = nature_lib[image_idx]

                    # Duplicate caption check against remote Buffer queue across target platforms.
                    captions = {
                        p: build_caption(
                            platform=p,
                            surah=passage["surah"],
                            first=passage["first"],
                            last=passage["last"],
                            image_author=image_info["author"],
                            cta_text=cfg["cta_text"],
                        )
                        for p in target_platforms
                    }
                    if any(
                        digest_text(captions[p].strip()) in remote_caption_hashes_by_platform[p]
                        for p in target_platforms
                    ):
                        skipped_keys.add(passage["passage_key"])
                        continue

                    if dry_run:
                        selected_passage = passage
                        selected_cycle = next_cycle
                        selected_image = image_info
                        break

                    mp4_path = tmp_root / f"quran_{passage['surah']:03d}_{passage['first']}_{passage['last']}.mp4"
                    try:
                        rendered = render_fn(
                            passage,
                            image_info,
                            mp4_path,
                            cache_dir=cache_dir,
                            handle=cfg["handle"],
                            cta_text=cfg["cta_text"],
                        )
                        selected_passage = passage
                        selected_cycle = next_cycle
                        selected_image = image_info
                        break
                    except PassageLayoutOverflowError as exc:
                        log("passage_layout_skipped", passage=passage["passage_key"], reason=str(exc))
                        skipped_keys.add(passage["passage_key"])
                        continue

                if selected_passage is None or selected_image is None:
                    break

                if dry_run:
                    for p in target_platforms:
                        available_by_platform[p] -= 1
                    results.append(
                        {
                            "passage_key": selected_passage["passage_key"],
                            "surah_name": selected_passage["surah_name"],
                            "slot_utc": slot["slot_utc"],
                            "slot_local": slot["slot_local"],
                            "platforms": target_platforms,
                            "dry_run": True,
                        }
                    )
                    skipped_keys.add(selected_passage["passage_key"])
                    continue

                assert rendered is not None
                state["cycle"] = selected_cycle
                state["image_cursor"] = (int(state.get("image_cursor", 0)) + 1) % len(nature_lib)

                captions = {
                    p: build_caption(
                        platform=p,
                        surah=selected_passage["surah"],
                        first=selected_passage["first"],
                        last=selected_passage["last"],
                        image_author=selected_image["author"],
                        cta_text=cfg["cta_text"],
                    )
                    for p in target_platforms
                }

                # Record intent BEFORE uploading so a runner crash mid-publish leaves a clean durable record.
                ts_now = now_iso()
                record = {
                    "passage_key": selected_passage["passage_key"],
                    "cycle": selected_cycle,
                    "surah": selected_passage["surah"],
                    "first": selected_passage["first"],
                    "last": selected_passage["last"],
                    "duration_s": rendered["duration_s"],
                    "mp4_sha256": rendered["mp4_sha256"],
                    "slot_utc": slot["slot_utc"],
                    "slot_local": slot["slot_local"],
                    "created_at": ts_now,
                    "platforms": {
                        p: {
                            "status": "uploading",
                            "slot_utc": slot["slot_utc"],
                            "caption_sha256": digest_text(captions[p].strip()),
                            "post_id_hash": "",
                            "attempts": 1,
                            "last_error": "",
                            "updated_at": ts_now,
                        }
                        for p in target_platforms
                    },
                }
                state["records"].append(record)
                store.save_state(state)

                # Upload MP4 ONCE and reuse the exact same Buffer asset_id across all target platforms.
                mp4_bytes = Path(rendered["output"]).read_bytes()
                fname = f"quran_{selected_passage['surah']:03d}_{selected_passage['first']}_{selected_passage['last']}.mp4"
                try:
                    asset = buf.upload_video_tus(org_id, fname, mp4_bytes)
                    asset_id = asset["id"]
                except BufferRateLimitError as exc:
                    state["rate_limit_cooldown_until"] = cooldown_until_iso(exc.retry_after_seconds, now_dt=current_dt)
                    for p in target_platforms:
                        record["platforms"][p]["status"] = "error"
                        record["platforms"][p]["last_error"] = redact(exc)
                        record["platforms"][p]["updated_at"] = now_iso()
                    store.save_state(state)
                    rate_limited = True
                    failures.append({"passage_key": selected_passage["passage_key"], "stage": "upload", "error": redact(exc)})
                    break
                except Exception as exc:  # noqa: BLE001
                    for p in target_platforms:
                        record["platforms"][p]["status"] = "error"
                        record["platforms"][p]["last_error"] = redact(exc)
                        record["platforms"][p]["updated_at"] = now_iso()
                    store.save_state(state)
                    failures.append({"passage_key": selected_passage["passage_key"], "stage": "upload", "error": redact(exc)})
                    continue

                per_platform_outcome: dict[str, str] = {}
                for p in target_platforms:
                    ch = resolved[p]
                    try:
                        post = buf.create_scheduled_video_post(
                            platform=p,
                            channel_id=ch["channel_id"],
                            text=captions[p],
                            asset_id=asset_id,
                            due_at=slot["slot_utc"],
                        )
                        record["platforms"][p]["status"] = "scheduled"
                        record["platforms"][p]["post_id_hash"] = short_hash(post["id"])
                        record["platforms"][p]["last_error"] = ""
                        record["platforms"][p]["updated_at"] = now_iso()
                        available_by_platform[p] = max(0, available_by_platform[p] - 1)
                        remote_caption_hashes_by_platform[p].add(record["platforms"][p]["caption_sha256"])
                        per_platform_outcome[p] = "scheduled"
                    except BufferRateLimitError as exc:
                        state["rate_limit_cooldown_until"] = cooldown_until_iso(exc.retry_after_seconds, now_dt=current_dt)
                        record["platforms"][p]["status"] = "error"
                        record["platforms"][p]["last_error"] = redact(exc)
                        record["platforms"][p]["updated_at"] = now_iso()
                        per_platform_outcome[p] = "rate_limited"
                        failures.append({"passage_key": selected_passage["passage_key"], "platform": p, "error": redact(exc)})
                        rate_limited = True
                    except BufferAmbiguousMutationError as exc:
                        # NEVER retry blindly on ambiguous timeout/5xx — persist 'ambiguous' and reconcile next run!
                        record["platforms"][p]["status"] = "ambiguous"
                        record["platforms"][p]["last_error"] = redact(exc)
                        record["platforms"][p]["updated_at"] = now_iso()
                        available_by_platform[p] = max(0, available_by_platform[p] - 1)
                        per_platform_outcome[p] = "ambiguous"
                        failures.append({"passage_key": selected_passage["passage_key"], "platform": p, "error": redact(exc)})
                    except Exception as exc:  # noqa: BLE001
                        record["platforms"][p]["status"] = "error"
                        record["platforms"][p]["last_error"] = redact(exc)
                        record["platforms"][p]["updated_at"] = now_iso()
                        per_platform_outcome[p] = "error"
                        failures.append({"passage_key": selected_passage["passage_key"], "platform": p, "error": redact(exc)})
                    finally:
                        store.save_state(state)

                results.append(
                    {
                        "passage_key": selected_passage["passage_key"],
                        "surah_name": selected_passage["surah_name"],
                        "duration_s": rendered["duration_s"],
                        "mp4_bytes": rendered["mp4_bytes"],
                        "slot_utc": slot["slot_utc"],
                        "slot_local": slot["slot_local"],
                        "platforms": per_platform_outcome,
                        "reused_single_upload": True,
                    }
                )
                if rate_limited:
                    break

        if not dry_run:
            state["last_run_at"] = now_iso()
            if failures:
                state["consecutive_errors"] = int(state.get("consecutive_errors", 0)) + 1
                state["last_run_status"] = "partial_error" if results else "error"
            elif rate_limited:
                state["last_run_status"] = "rate_limit_cooldown"
            else:
                state["consecutive_errors"] = 0
                state["last_run_status"] = "ok"
            # Retain recent 500 records to keep state compact across years of daily runs.
            if len(state["records"]) > 500:
                state["records"] = state["records"][-500:]
            store.save_state(state)

        return {
            "status": "rate_limit_cooldown" if rate_limited else ("partial_error" if failures else "ok"),
            "dry_run": dry_run,
            "scheduled_videos": len(results),
            "items": results,
            "failures": failures,
            "reconciliation": reconcile_summary,
            "available_after": available_by_platform,
            "rate_limits": buf.last_rate_limits,
        }
