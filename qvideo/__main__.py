"""Command-line entry point for Quran Automation Lite."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .common import ROOT, log, redact
from .automation.git_state import pull_state_branch, push_state_branch
from .automation.workflows import (
    run_activate,
    run_autopilot,
    run_doctor,
    run_pause_resume,
    run_preview,
    run_setup,
    run_status,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m qvideo", description="Quran Automation Lite CLI")
    parser.add_argument("--state-dir", type=Path, default=ROOT / ".qvideo-state")
    parser.add_argument("--cache-dir", type=Path, default=ROOT / ".qvideo-cache")

    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="Verify FFmpeg, fonts, and Quran dataset integrity")

    p_setup = sub.add_parser("setup", help="Validate configuration, check Buffer, and save settings")
    p_setup.add_argument("--handle", default="")
    p_setup.add_argument("--timezone", default="UTC")
    p_setup.add_argument("--videos-per-day", type=int, default=3)
    p_setup.add_argument("--posting-times", default="09:00,17:00,21:00")
    p_setup.add_argument("--duration-profile", default="15-20s")
    p_setup.add_argument("--enabled-platforms", default="facebook,instagram,tiktok")
    p_setup.add_argument("--cta-text", default="")
    p_setup.add_argument("--facebook-channel", default="")
    p_setup.add_argument("--instagram-channel", default="")
    p_setup.add_argument("--tiktok-channel", default="")
    p_setup.add_argument("--allow-no-buffer", action="store_true")

    p_prev = sub.add_parser("preview", help="Generate downloadable QC-verified Quran preview MP4(s)")
    p_prev.add_argument("--output-dir", type=Path, default=ROOT / "previews")
    p_prev.add_argument("--count", type=int, default=1)
    p_prev.add_argument("--passage-index", type=int, default=0)
    p_prev.add_argument("--handle", default=None)
    p_prev.add_argument("--cta-text", default=None)
    p_prev.add_argument("--duration-profile", default=None)

    p_act = sub.add_parser("activate", help="Explicitly activate automatic Buffer scheduling")
    p_act.add_argument("--confirm", required=True)
    p_act.add_argument("--skip-initial-batch", action="store_true")
    p_act.add_argument("--initial-max-videos", type=int, default=3)

    p_auto = sub.add_parser("autopilot", help="Run one Daily Autopilot queue replenishment cycle")
    p_auto.add_argument("--dry-run", action="store_true")
    p_auto.add_argument("--max-videos", type=int, default=4)

    p_pr = sub.add_parser("pause-resume", help="Pause, resume, or disable automation")
    p_pr.add_argument("--action", choices=("pause", "resume", "disable"), required=True)

    sub.add_parser("status", help="Inspect current configuration, state, and live Buffer queues")

    p_pull = sub.add_parser("state-pull", help="Pull durable state from orphan qvideo-state Git branch")
    p_pull.add_argument("--repo-dir", type=Path, default=ROOT)

    p_push = sub.add_parser("state-push", help="Push durable state to orphan qvideo-state Git branch")
    p_push.add_argument("--repo-dir", type=Path, default=ROOT)
    p_push.add_argument("--message", default="chore(state): update automation state")
    return parser


def main(argv: list[str] | None = None) -> dict:
    args = build_parser().parse_args(argv)
    if args.command == "doctor":
        return run_doctor()
    if args.command == "setup":
        raw_cfg = {
            "handle": args.handle,
            "timezone": args.timezone,
            "videos_per_day": args.videos_per_day,
            "posting_times": args.posting_times,
            "duration_profile": args.duration_profile,
            "enabled_platforms": args.enabled_platforms,
            "cta_text": args.cta_text,
            "channel_selectors": {
                "facebook": args.facebook_channel,
                "instagram": args.instagram_channel,
                "tiktok": args.tiktok_channel,
            },
        }
        return run_setup(
            state_dir=args.state_dir,
            raw_config=raw_cfg,
            require_buffer=not args.allow_no_buffer,
        )
    if args.command == "preview":
        return run_preview(
            state_dir=args.state_dir,
            cache_dir=args.cache_dir,
            output_dir=args.output_dir,
            count=args.count,
            passage_index=args.passage_index,
            handle_override=args.handle,
            cta_override=args.cta_text,
            duration_override=args.duration_profile,
        )
    if args.command == "activate":
        return run_activate(
            state_dir=args.state_dir,
            cache_dir=args.cache_dir,
            confirmation=args.confirm,
            schedule_initial_batch=not args.skip_initial_batch,
            initial_max_videos=args.initial_max_videos,
        )
    if args.command == "autopilot":
        return run_autopilot(
            state_dir=args.state_dir,
            cache_dir=args.cache_dir,
            dry_run=args.dry_run,
            max_videos=args.max_videos,
        )
    if args.command == "pause-resume":
        return run_pause_resume(state_dir=args.state_dir, action=args.action)
    if args.command == "status":
        return run_status(state_dir=args.state_dir)
    if args.command == "state-pull":
        return pull_state_branch(repo_dir=args.repo_dir, dest_dir=args.state_dir)
    if args.command == "state-push":
        return push_state_branch(repo_dir=args.repo_dir, src_dir=args.state_dir, commit_message=args.message)
    raise ValueError(f"Unknown command: {args.command}")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        result = main()
        print(json.dumps(result, indent=2, ensure_ascii=False))
        failed = isinstance(result, dict) and (
            result.get("status") == "action_required" or bool(result.get("failures"))
        )
        sys.exit(1 if failed else 0)
    except Exception as exc:  # noqa: BLE001
        log("cli_error", error=redact(exc))
        sys.exit(1)
