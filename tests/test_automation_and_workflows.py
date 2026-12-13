"""End-to-end automation, queue cap, duplicate prevention, recovery, concurrency, and Git state tests."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from qvideo.automation.config import build_validated_config
from qvideo.automation.git_state import pull_state_branch, push_state_branch
from qvideo.automation.scheduler import allocate_future_slots, run_replenish_cycle
from qvideo.automation.state import StateStore, state_lock
from qvideo.automation.workflows import run_activate, run_pause_resume, run_setup, run_status
from qvideo.common import iso_utc
from qvideo.publishing.buffer_client import BufferAmbiguousMutationError, BufferRateLimitError


class _MockBufferBackend:
    """In-memory Buffer mock that simulates channels, single tus upload reuse, posts, timeouts, and 429s."""

    def __init__(self):
        self.api_key = "test-mock-key"
        self.last_rate_limits = {"15m": {"remaining": 140, "reset_seconds": 800}}
        self.uploads: list[tuple[str, str, int]] = []
        self.posts: dict[str, list[dict]] = {"facebook": [], "instagram": [], "tiktok": []}
        self.next_post_seq = 1
        self.next_asset_seq = 1
        self.fail_next_ambiguous_on: str | None = None
        self.ambiguous_actually_succeeded = True
        self.trigger_429_next = False
        self.channels = {
            "facebook": {
                "organization_id": "org_test",
                "organization_name": "Test Org",
                "org_scheduled_limit": 10,
                "org_channels_limit": 3,
                "effective_max_scheduled": 10,
                "channel_id": "ch_fb",
                "fingerprint": "1111111111111111",
                "service": "facebook",
                "type": "page",
                "name": "Quran FB",
                "display_name": "Quran FB",
                "label": "Quran FB",
                "is_disconnected": False,
                "is_locked": False,
                "is_queue_paused": False,
                "allowed_actions": ["scheduleUpdates"],
                "scopes": [],
                "default_to_reminders": False,
                "auto_publish_issues": [],
            },
            "instagram": {
                "organization_id": "org_test",
                "organization_name": "Test Org",
                "org_scheduled_limit": 10,
                "org_channels_limit": 3,
                "effective_max_scheduled": 10,
                "channel_id": "ch_ig",
                "fingerprint": "2222222222222222",
                "service": "instagram",
                "type": "business",
                "name": "@quran_ig",
                "display_name": "@quran_ig",
                "label": "@quran_ig",
                "is_disconnected": False,
                "is_locked": False,
                "is_queue_paused": False,
                "allowed_actions": ["scheduleUpdates"],
                "scopes": [],
                "default_to_reminders": False,
                "auto_publish_issues": [],
            },
            "tiktok": {
                "organization_id": "org_test",
                "organization_name": "Test Org",
                "org_scheduled_limit": 10,
                "org_channels_limit": 3,
                "effective_max_scheduled": 10,
                "channel_id": "ch_tt",
                "fingerprint": "3333333333333333",
                "service": "tiktok",
                "type": "profile",
                "name": "@quran_tt",
                "display_name": "@quran_tt",
                "label": "@quran_tt",
                "is_disconnected": False,
                "is_locked": False,
                "is_queue_paused": False,
                "allowed_actions": ["scheduleUpdates"],
                "scopes": [],
                "default_to_reminders": False,
                "auto_publish_issues": [],
            },
        }

    def rate_limit_exhausted(self, *, reserve: int = 5):
        for info in self.last_rate_limits.values():
            if info["remaining"] <= reserve:
                return True, info["reset_seconds"]
        return False, 0

    def discover_channels(self, *, enabled_platforms=("facebook", "instagram", "tiktok"), channel_selectors=None):
        resolved = {p: self.channels[p] for p in enabled_platforms}
        return {
            "organizations_count": 1,
            "total_connected_channels": 3,
            "resolved": resolved,
            "missing": [],
            "ambiguous": {},
            "incompatible": {},
            "shared_organization_id": "org_test",
            "multiple_organizations": False,
            "rate_limits": self.last_rate_limits,
        }

    def list_channel_posts(self, org_id, channel_id, *, statuses=("draft", "scheduled", "sending", "sent", "error"), limit=100):
        platform = next(p for p, c in self.channels.items() if c["channel_id"] == channel_id)
        return [p for p in self.posts[platform] if p["status"] in statuses][:limit]

    def upload_video_tus(self, org_id, filename, video_bytes):
        if self.trigger_429_next:
            self.trigger_429_next = False
            raise BufferRateLimitError("HTTP 429", retry_after_seconds=600)
        aid = f"asset_{self.next_asset_seq}"
        self.next_asset_seq += 1
        self.uploads.append((org_id, filename, len(video_bytes)))
        return {"id": aid, "status": "ready"}

    def create_scheduled_video_post(self, *, platform, channel_id, text, asset_id, due_at):
        if self.fail_next_ambiguous_on == platform:
            self.fail_next_ambiguous_on = None
            if self.ambiguous_actually_succeeded:
                pid = f"post_{self.next_post_seq}"
                self.next_post_seq += 1
                self.posts[platform].append(
                    {"id": pid, "channelId": channel_id, "status": "scheduled", "dueAt": iso_utc(due_at), "text": text, "assets": [{"id": asset_id}]}
                )
            raise BufferAmbiguousMutationError("Simulated gateway timeout after remote write")
        pid = f"post_{self.next_post_seq}"
        self.next_post_seq += 1
        post = {
            "id": pid,
            "channelId": channel_id,
            "status": "scheduled",
            "dueAt": iso_utc(due_at),
            "text": text,
            "schedulingType": "automatic",
            "assets": [{"id": asset_id}],
        }
        self.posts[platform].append(post)
        return post


def _fake_render_factory():
    calls = []

    def _render(passage, image_info, output_path, **kwargs):
        calls.append(passage["passage_key"])
        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = f"FAKE_MP4_{passage['passage_key']}".encode("utf-8")
        p.write_bytes(payload)
        return {
            "output": str(p),
            "passage_key": passage["passage_key"],
            "surah": passage["surah"],
            "surah_name": passage["surah_name"],
            "first": passage["first"],
            "last": passage["last"],
            "duration_s": round(passage["duration_ms"] / 1000.0, 2),
            "mp4_sha256": f"sha_{passage['passage_key'].replace(':', '_')}",
            "mp4_bytes": len(payload),
        }

    return calls, _render


class AutomationAndWorkflowTests(unittest.TestCase):
    def test_config_validation_rejects_bad_inputs(self):
        cfg = build_validated_config(
            {
                "handle": "my_page",
                "timezone": "Africa/Algiers",
                "videos_per_day": 3,
                "posting_times": "21:00,09:00,17:00",
                "duration_profile": "15-20s",
                "enabled_platforms": "facebook,instagram,tiktok",
                "cta_text": "أعجبك المقطع؟ شاركه",
            }
        )
        self.assertEqual(cfg["handle"], "@my_page")
        self.assertEqual(cfg["posting_times"], ["09:00", "17:00", "21:00"])

        for bad in (
            {"handle": "@bad handle!"},
            {"timezone": "Invalid/Mars_City"},
            {"videos_per_day": 5},
            {"videos_per_day": 3, "posting_times": "09:00,17:00"},
            {"posting_times": "25:99,09:00,10:00"},
            {"duration_profile": "60s"},
            {"enabled_platforms": "myspace"},
            {"cta_text": "bad {ass} injection"},
        ):
            with self.assertRaises(ValueError):
                build_validated_config(bad)

    def test_state_store_blocks_pii_and_secrets(self):
        with tempfile.TemporaryDirectory() as td:
            store = StateStore(td)
            for forbidden in (
                {"api_key": "abc"},
                {"email": "user@example.com"},
                {"records": [{"channel_id": "ch_1"}]},
                {"records": [{"note": "contact test@example.com"}]},
            ):
                with self.assertRaises(ValueError):
                    store.save_state(forbidden)

    def test_fresh_setup_disabled_by_default_activate_and_pause_resume(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            state_dir = root / "state"
            cache_dir = root / "cache"
            buf = _MockBufferBackend()
            render_calls, render_fn = _fake_render_factory()

            setup_res = run_setup(
                state_dir=state_dir,
                raw_config={"handle": "@demo_quran", "timezone": "UTC", "videos_per_day": 3, "posting_times": "09:00,17:00,21:00"},
                client=buf,
            )
            self.assertEqual(setup_res["status"], "ready")
            self.assertFalse(setup_res["automation_enabled"])

            # Autopilot must refuse to publish while disabled by default
            skip_res = run_replenish_cycle(state_dir=state_dir, cache_dir=cache_dir, client=buf, render_fn=render_fn)
            self.assertEqual(skip_res["status"], "skipped_disabled")
            self.assertEqual(len(render_calls), 0)

            # Wrong confirmation word rejected
            with self.assertRaises(ValueError):
                run_activate(state_dir=state_dir, cache_dir=cache_dir, confirmation="yes", client=buf, render_fn=render_fn)

            # Activate schedules initial batch, rendering ONCE & uploading ONCE per video across all 3 platforms!
            act = run_activate(
                state_dir=state_dir,
                cache_dir=cache_dir,
                confirmation="ACTIVATE",
                initial_max_videos=2,
                client=buf,
                render_fn=render_fn,
            )
            self.assertEqual(act["status"], "activated")
            self.assertEqual(len(render_calls), 2)
            self.assertEqual(len(buf.uploads), 2)  # Uploaded ONCE per video, reused across 3 channels!
            self.assertEqual(len(buf.posts["facebook"]), 2)
            self.assertEqual(len(buf.posts["instagram"]), 2)
            self.assertEqual(len(buf.posts["tiktok"]), 2)
            # Confirm exact same Buffer asset_id reused across all 3 platforms for video 1
            self.assertEqual(
                buf.posts["facebook"][0]["assets"][0]["id"],
                buf.posts["instagram"][0]["assets"][0]["id"],
            )
            self.assertEqual(
                buf.posts["facebook"][0]["assets"][0]["id"],
                buf.posts["tiktok"][0]["assets"][0]["id"],
            )

            # Pause blocks autopilot while preserving all Buffer posts untouched
            run_pause_resume(state_dir=state_dir, action="pause")
            paused_res = run_replenish_cycle(state_dir=state_dir, cache_dir=cache_dir, client=buf, render_fn=render_fn)
            self.assertEqual(paused_res["status"], "skipped_paused")
            self.assertEqual(len(buf.posts["facebook"]), 2)

            run_pause_resume(state_dir=state_dir, action="resume")
            st = run_status(state_dir=state_dir, client=buf)
            self.assertTrue(st["automation_enabled"])
            self.assertFalse(st["paused"])
            self.assertEqual(st["live_buffer"]["queues"]["facebook"]["scheduled"], 2)

    def test_queue_cap_preserves_existing_user_posts(self):
        with tempfile.TemporaryDirectory() as td:
            state_dir = Path(td) / "state"
            cache_dir = Path(td) / "cache"
            buf = _MockBufferBackend()
            render_calls, render_fn = _fake_render_factory()

            # Pre-populate Buffer with manual user-created posts (7 FB, 8 IG, 9 TT)
            base_dt = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
            for idx in range(7):
                buf.posts["facebook"].append(
                    {"id": f"user_fb_{idx}", "channelId": "ch_fb", "status": "scheduled", "dueAt": (base_dt + timedelta(hours=idx * 6)).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "text": f"User FB {idx}"}
                )
            for idx in range(8):
                buf.posts["instagram"].append(
                    {"id": f"user_ig_{idx}", "channelId": "ch_ig", "status": "scheduled", "dueAt": (base_dt + timedelta(hours=idx * 6)).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "text": f"User IG {idx}"}
                )
            for idx in range(9):
                buf.posts["tiktok"].append(
                    {"id": f"user_tt_{idx}", "channelId": "ch_tt", "status": "scheduled", "dueAt": (base_dt + timedelta(hours=idx * 6)).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "text": f"User TT {idx}"}
                )

            run_setup(state_dir=state_dir, raw_config={"timezone": "UTC"}, client=buf)
            run_activate(state_dir=state_dir, cache_dir=cache_dir, confirmation="ACTIVATE", schedule_initial_batch=False, client=buf)

            res = run_replenish_cycle(
                state_dir=state_dir,
                cache_dir=cache_dir,
                client=buf,
                max_videos=4,
                now_dt=base_dt - timedelta(hours=2),
                render_fn=render_fn,
            )
            self.assertEqual(res["status"], "ok")
            # Every platform capped at exactly 10 (including user posts), and zero user posts deleted!
            self.assertEqual(len(buf.posts["facebook"]), 10)
            self.assertEqual(len(buf.posts["instagram"]), 10)
            self.assertEqual(len(buf.posts["tiktok"]), 10)
            self.assertTrue(all(any(p["id"] == f"user_fb_{i}" for p in buf.posts["facebook"]) for i in range(7)))
            self.assertEqual(len(render_calls), 3)  # Max open slots across platforms was 3

    def test_ambiguous_timeout_recovery_prevents_duplicates(self):
        with tempfile.TemporaryDirectory() as td:
            state_dir = Path(td) / "state"
            cache_dir = Path(td) / "cache"
            buf = _MockBufferBackend()
            buf.fail_next_ambiguous_on = "instagram"
            buf.ambiguous_actually_succeeded = True
            _, render_fn = _fake_render_factory()

            run_setup(state_dir=state_dir, raw_config={"timezone": "UTC"}, client=buf)
            run_activate(state_dir=state_dir, cache_dir=cache_dir, confirmation="ACTIVATE", schedule_initial_batch=False, client=buf)

            # Run 1: Instagram times out after Buffer actually saved the post -> marked 'ambiguous'
            r1 = run_replenish_cycle(state_dir=state_dir, cache_dir=cache_dir, client=buf, max_videos=1, render_fn=render_fn)
            self.assertEqual(r1["status"], "partial_error")
            st1 = StateStore(state_dir).load_state()
            self.assertEqual(st1["records"][0]["platforms"]["instagram"]["status"], "ambiguous")
            self.assertEqual(len(buf.posts["instagram"]), 1)

            # Run 2: Reconciliation resolves 'ambiguous' -> 'scheduled' by caption hash & slot without duplicating!
            r2 = run_replenish_cycle(state_dir=state_dir, cache_dir=cache_dir, client=buf, max_videos=1, render_fn=render_fn)
            self.assertEqual(r2["reconciliation"]["instagram"]["resolved_ambiguous"], 1)
            st2 = StateStore(state_dir).load_state()
            self.assertEqual(st2["records"][0]["platforms"]["instagram"]["status"], "scheduled")
            # Now 2 distinct videos total on IG (first reconciled + second new), zero duplicate captions!
            ig_texts = [p["text"] for p in buf.posts["instagram"]]
            self.assertEqual(len(ig_texts), 2)
            self.assertEqual(len(set(ig_texts)), 2)

    def test_multi_day_replenishment_simulation_and_rate_limit_cooldown(self):
        with tempfile.TemporaryDirectory() as td:
            state_dir = Path(td) / "state"
            cache_dir = Path(td) / "cache"
            buf = _MockBufferBackend()
            _, render_fn = _fake_render_factory()

            run_setup(state_dir=state_dir, raw_config={"timezone": "UTC", "videos_per_day": 3, "posting_times": "09:00,17:00,21:00"}, client=buf)
            run_activate(state_dir=state_dir, cache_dir=cache_dir, confirmation="ACTIVATE", schedule_initial_batch=False, client=buf)

            # Simulate 5 consecutive days of automatic replenishment as past Buffer posts move scheduled -> sent
            day0 = datetime(2026, 12, 20, 6, 0, tzinfo=UTC)
            for day_idx in range(5):
                sim_now = day0 + timedelta(days=day_idx)
                for plat in ("facebook", "instagram", "tiktok"):
                    for post in buf.posts[plat]:
                        due = datetime.fromisoformat(post["dueAt"].replace("Z", "+00:00"))
                        if post["status"] == "scheduled" and due <= sim_now:
                            post["status"] = "sent"
                res = run_replenish_cycle(
                    state_dir=state_dir,
                    cache_dir=cache_dir,
                    client=buf,
                    max_videos=4,
                    now_dt=sim_now,
                    render_fn=render_fn,
                )
                self.assertIn(res["status"], ("ok", "queue_full"))
                for plat in ("facebook", "instagram", "tiktok"):
                    live_sched = sum(1 for p in buf.posts[plat] if p["status"] == "scheduled")
                    self.assertLessEqual(live_sched, 10)

            # Verify zero duplicate passages across all 5 days
            all_fb_texts = [p["text"] for p in buf.posts["facebook"]]
            self.assertGreaterEqual(len(all_fb_texts), 12)
            self.assertEqual(len(all_fb_texts), len(set(all_fb_texts)))

            # Trigger HTTP 429 rate-limit cooldown and confirm next run honors cooldown cleanly
            sim_after = day0 + timedelta(days=6)
            for plat in ("facebook", "instagram", "tiktok"):
                for post in buf.posts[plat]:
                    post["status"] = "sent"
            buf.trigger_429_next = True
            rl_res = run_replenish_cycle(
                state_dir=state_dir, cache_dir=cache_dir, client=buf, max_videos=1, now_dt=sim_after, render_fn=render_fn
            )
            self.assertEqual(rl_res["status"], "rate_limit_cooldown")
            cooldown_skip = run_replenish_cycle(
                state_dir=state_dir,
                cache_dir=cache_dir,
                client=buf,
                max_videos=1,
                now_dt=sim_after + timedelta(minutes=2),
                render_fn=render_fn,
            )
            self.assertEqual(cooldown_skip["status"], "rate_limit_cooldown")

    def test_concurrent_state_lock_blocks_second_runner(self):
        import sys

        with tempfile.TemporaryDirectory() as td:
            with state_lock(td):
                with self.assertRaises(RuntimeError):
                    with state_lock(td):
                        pass
                # Also verify a separate OS subprocess cannot acquire the lock concurrently.
                probe_code = (
                    "from qvideo.automation.state import state_lock\n"
                    f"with state_lock({td!r}):\n"
                    "    pass\n"
                )
                child = subprocess.run([sys.executable, "-c", probe_code], capture_output=True, text=True)
                self.assertNotEqual(child.returncode, 0)
                self.assertIn("already active", child.stderr)

    def test_orphan_git_state_branch_pull_and_push(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bare = root / "remote.git"
            repo = root / "repo"
            state_out = root / "state-out"
            state_in = root / "state-in"
            bare.mkdir()
            repo.mkdir()

            subprocess.run(["git", "init", "--bare", "-q", str(bare)], check=True)
            subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", str(bare)], check=True)

            # Before first push, pull returns branch_not_initialized cleanly
            p0 = pull_state_branch(repo_dir=repo, dest_dir=state_in)
            self.assertFalse(p0["pulled"])

            store = StateStore(state_out)
            store.save_config({"handle": "@git_test", "timezone": "Asia/Riyadh"})
            st = store.load_state()
            st["setup_completed"] = True
            store.save_state(st)

            pushed = push_state_branch(repo_dir=repo, src_dir=state_out, commit_message="test state")
            self.assertTrue(pushed["pushed"])

            # Fresh runner pulls from qvideo-state branch cleanly
            p1 = pull_state_branch(repo_dir=repo, dest_dir=state_in)
            self.assertTrue(p1["pulled"])
            restored_store = StateStore(state_in)
            self.assertEqual(restored_store.load_config()["handle"], "@git_test")
            self.assertTrue(restored_store.load_state()["setup_completed"])

    def test_slot_allocation_skips_colliding_user_slots(self):
        now_dt = datetime(2026, 12, 20, 8, 0, tzinfo=UTC)
        occupied = {"2026-12-20T09:02:00.000Z"}  # Within 5 min of 09:00 -> must skip 09:00!
        slots = allocate_future_slots(
            timezone_name="UTC",
            posting_times=["09:00", "17:00", "21:00"],
            count=2,
            occupied_utc_isos=occupied,
            now_dt=now_dt,
        )
        self.assertEqual([s["slot_utc"] for s in slots], ["2026-12-20T17:00:00.000Z", "2026-12-20T21:00:00.000Z"])


if __name__ == "__main__":
    unittest.main()
