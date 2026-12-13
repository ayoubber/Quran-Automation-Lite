"""Durable atomic JSON state store with OS locking and strict zero-secret / zero-PII enforcement."""

from __future__ import annotations

import json
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path

from ..common import now_iso
from .config import DEFAULT_CONFIG, build_validated_config

CONFIG_FILENAME = "config.json"
STATE_FILENAME = "state.json"
BACKUP_STATE_FILENAME = "state.prev.json"
LOCK_FILENAME = ".qvideo.lock"

_FORBIDDEN_KEY_NAMES = frozenset(
    {
        "api_key",
        "access_token",
        "token",
        "secret",
        "password",
        "email",
        "account_id",
        "organization_id",
        "org_id",
        "channel_id",
        "buffer_post_id",
        "external_link",
    }
)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def default_state() -> dict:
    """Return a clean initial state with publishing explicitly disabled by default."""
    return {
        "schema_version": 1,
        "setup_completed": False,
        "automation_enabled": False,
        "paused": False,
        "activated_at": "",
        "paused_at": "",
        "last_run_at": "",
        "last_run_status": "never_run",
        "rate_limit_cooldown_until": "",
        "consecutive_errors": 0,
        "image_cursor": 0,
        "cycle": 1,
        "records": [],
    }


def _assert_no_sensitive_data(obj: object, path: str = "root") -> None:
    """Fail closed if any sensitive key name, secret env value, or email appears in persisted state."""
    secrets = [
        os.environ.get(name, "").strip()
        for name in ("BUFFER_API_KEY", "QVIDEO_BUFFER_API_KEY", "GITHUB_TOKEN", "GH_TOKEN")
        if os.environ.get(name, "").strip()
    ]
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in _FORBIDDEN_KEY_NAMES:
                raise ValueError(f"Refusing to persist sensitive field '{k}' at {path}")
            _assert_no_sensitive_data(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_no_sensitive_data(item, f"{path}[{idx}]")
    elif isinstance(obj, str):
        for sec in secrets:
            if sec and sec in obj:
                raise ValueError(f"Refusing to persist secret material at {path}")
        if _EMAIL_RE.search(obj):
            raise ValueError(f"Refusing to persist email address at {path}")


def _atomic_write_json(path: Path, payload: dict) -> None:
    _assert_no_sensitive_data(payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        handle.write(serialized)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        tmp.replace(path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


@contextmanager
def state_lock(state_dir: str | Path):
    """Process-safe OS file lock preventing concurrent local or runner mutations."""
    folder = Path(state_dir)
    folder.mkdir(parents=True, exist_ok=True)
    lock_path = folder / LOCK_FILENAME
    with lock_path.open("a+b") as lock_file:
        lock_file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Another Quran Automation Lite run is already active in this state directory") from exc
        try:
            yield
        finally:
            try:
                if os.name == "nt":
                    import msvcrt

                    lock_file.seek(0)
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(lock_file, fcntl.LOCK_UN)
            except OSError:
                pass


class StateStore:
    """Durable file-backed store for validated non-sensitive config and per-platform publishing ledger."""

    def __init__(self, state_dir: str | Path):
        self.dir = Path(state_dir)
        self.config_path = self.dir / CONFIG_FILENAME
        self.state_path = self.dir / STATE_FILENAME
        self.backup_path = self.dir / BACKUP_STATE_FILENAME

    def load_config(self) -> dict:
        if not self.config_path.is_file():
            return build_validated_config(DEFAULT_CONFIG)
        raw = json.loads(self.config_path.read_text("utf-8"))
        return build_validated_config(raw)

    def save_config(self, cfg: dict) -> dict:
        validated = build_validated_config(cfg)
        _atomic_write_json(self.config_path, validated)
        return validated

    def load_state(self) -> dict:
        for candidate in (self.state_path, self.backup_path):
            if not candidate.is_file():
                continue
            try:
                data = json.loads(candidate.read_text("utf-8"))
                if isinstance(data, dict) and isinstance(data.get("records"), list):
                    merged = {**default_state(), **data}
                    return merged
            except (OSError, json.JSONDecodeError):
                continue
        return default_state()

    def save_state(self, state: dict) -> dict:
        clean = {**default_state(), **state}
        clean["updated_at"] = now_iso()
        _assert_no_sensitive_data(clean)
        if self.state_path.is_file():
            try:
                existing = json.loads(self.state_path.read_text("utf-8"))
                _atomic_write_json(self.backup_path, existing)
            except (OSError, json.JSONDecodeError, ValueError):
                pass
        _atomic_write_json(self.state_path, clean)
        return clean
