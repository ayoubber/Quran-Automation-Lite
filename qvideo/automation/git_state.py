"""Durable orphan Git branch (`qvideo-state`) sync for serverless GitHub Actions state persistence."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from ..common import redact

STATE_BRANCH = "qvideo-state"
STATE_FILES = ("config.json", "state.json", "state.prev.json")


def _git(args: list[str], *, cwd: Path, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {redact(proc.stderr or proc.stdout)}")
    return proc


def pull_state_branch(*, repo_dir: str | Path, dest_dir: str | Path, remote: str = "origin", branch: str = STATE_BRANCH) -> dict:
    """Fetch the orphan qvideo-state branch into dest_dir without altering the main working tree."""
    repo = Path(repo_dir).resolve()
    dest = Path(dest_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)

    probe = _git(["ls-remote", "--heads", remote, branch], cwd=repo, check=False)
    if probe.returncode != 0 or not probe.stdout.strip():
        return {"pulled": False, "status": "branch_not_initialized", "branch": branch}

    _git(["fetch", remote, f"refs/heads/{branch}:refs/remotes/{remote}/{branch}"], cwd=repo)
    restored: list[str] = []
    for fname in STATE_FILES:
        show = _git(["show", f"refs/remotes/{remote}/{branch}:{fname}"], cwd=repo, check=False)
        if show.returncode == 0 and show.stdout:
            (dest / fname).write_text(show.stdout, encoding="utf-8")
            restored.append(fname)
    return {"pulled": True, "status": "restored", "branch": branch, "files": restored}


def push_state_branch(
    *,
    repo_dir: str | Path,
    src_dir: str | Path,
    commit_message: str,
    remote: str = "origin",
    branch: str = STATE_BRANCH,
    max_attempts: int = 3,
) -> dict:
    """Commit ONLY validated state JSON files to the orphan qvideo-state branch (never force-pushes)."""
    repo = Path(repo_dir).resolve()
    src = Path(src_dir).resolve()
    present = [fname for fname in STATE_FILES if (src / fname).is_file()]
    if not present:
        return {"pushed": False, "status": "no_state_files"}

    remote_url = _git(["remote", "get-url", remote], cwd=repo).stdout.strip()
    last_err = ""
    for attempt in range(max_attempts):
        with tempfile.TemporaryDirectory(prefix="qvideo-git-state-") as td:
            work = Path(td)
            _git(["init", "-q"], cwd=work)
            _git(["config", "user.name", "Quran Automation Lite Bot"], cwd=work)
            _git(["config", "user.email", "github-actions[bot]@users.noreply.github.com"], cwd=work)
            _git(["remote", "add", "origin", remote_url], cwd=work)

            # Propagate GitHub Actions extraheader authentication when present in parent repo config.
            extra_hdr = _git(["config", "--get", "http.https://github.com/.extraheader"], cwd=repo, check=False)
            if extra_hdr.returncode == 0 and extra_hdr.stdout.strip():
                _git(["config", "http.https://github.com/.extraheader", extra_hdr.stdout.strip()], cwd=work)

            exists = _git(["ls-remote", "--heads", "origin", branch], cwd=work, check=False)
            if exists.returncode == 0 and exists.stdout.strip():
                _git(["fetch", "origin", branch], cwd=work)
                _git(["checkout", "-q", "-B", branch, "FETCH_HEAD"], cwd=work)
            else:
                _git(["checkout", "-q", "--orphan", branch], cwd=work)

            for fname in present:
                shutil.copyfile(src / fname, work / fname)

            _git(["add", *present], cwd=work)
            diff = _git(["diff", "--cached", "--quiet"], cwd=work, check=False)
            if diff.returncode == 0:
                return {"pushed": False, "status": "unchanged", "branch": branch}

            _git(["commit", "-q", "-m", commit_message], cwd=work)
            push = _git(["push", "origin", f"HEAD:refs/heads/{branch}"], cwd=work, check=False)
            if push.returncode == 0:
                return {"pushed": True, "status": "pushed", "branch": branch, "files": present, "attempt": attempt + 1}
            last_err = redact(push.stderr or push.stdout)
    raise RuntimeError(f"Failed to push {branch} after {max_attempts} non-force attempts: {last_err}")
