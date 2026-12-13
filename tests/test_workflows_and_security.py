"""GitHub Actions workflow YAML lint, dependency pin checks, and pre-release secret/PII scan."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

from qvideo.common import ROOT

EXPECTED_WORKFLOWS = (
    "01-setup.yml",
    "02-preview.yml",
    "03-activate.yml",
    "04-autopilot.yml",
    "05-pause-resume.yml",
    "06-status.yml",
    "ci.yml",
)

STATE_WRITING_WORKFLOWS = frozenset(
    {"01-setup.yml", "03-activate.yml", "04-autopilot.yml", "05-pause-resume.yml"}
)
READ_ONLY_WORKFLOWS = frozenset({"02-preview.yml", "06-status.yml", "ci.yml"})

# Patterns that must NEVER appear anywhere in the public open-source codebase.
FORBIDDEN_PATTERNS = (
    (r"sadeka_jariya", "private production handle"),
    (r"UCLH9cHJ5cSWFtIWNO_REtXQ", "private YouTube channel ID"),
    (r"MnAQ2wOy4HM", "private POC video ID"),
    (r"E:\\Quran-Automation", "hardcoded Windows production path"),
    (r"C:\\Users\\", "hardcoded local user path"),
    (r"AIza[0-9A-Za-z\-_]{35}", "Google API key"),
    (r"ghp_[0-9A-Za-z]{36}", "GitHub personal access token"),
    (r"github_pat_[0-9A-Za-z_]{40,}", "GitHub fine-grained token"),
    (r"EAA[A-Za-z0-9]{40,}", "Meta access token"),
    (r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----", "private cryptographic key"),
    (r"docs\.google\.com/spreadsheets/d/[A-Za-z0-9\-_]{20,}", "Google Sheet ID"),
    (r"drive\.google\.com/drive/folders/[A-Za-z0-9\-_]{20,}", "Google Drive folder ID"),
)

SCAN_EXCLUDED_DIRS = frozenset({".git", ".venv", "__pycache__", ".qvideo-cache", ".qvideo-state", "samples", "work"})
SCAN_TEXT_EXTENSIONS = frozenset({".py", ".yml", ".yaml", ".md", ".txt", ".json", ".csv", ".svg", ".toml", ""})


class WorkflowsAndSecurityTests(unittest.TestCase):
    def test_all_workflows_valid_secure_and_bounded(self):
        wf_dir = ROOT / ".github" / "workflows"
        for fname in EXPECTED_WORKFLOWS:
            path = wf_dir / fname
            self.assertTrue(path.is_file(), f"Missing workflow: {fname}")
            raw_text = path.read_text("utf-8")
            doc = yaml.safe_load(raw_text)
            self.assertIsInstance(doc, dict)
            self.assertIn("name", doc)
            # PyYAML 1.1 parses bare `on:` as boolean True
            on_block = doc.get("on") if "on" in doc else doc.get(True)
            self.assertIsInstance(on_block, dict, f"Missing 'on' trigger block in {fname}")

            if "workflow_dispatch" in on_block and isinstance(on_block["workflow_dispatch"], dict):
                inputs = on_block["workflow_dispatch"].get("inputs") or {}
                self.assertLessEqual(len(inputs), 10, f"{fname} exceeds GitHub's 10-input workflow_dispatch limit")

            perms = doc.get("permissions") or {}
            if fname in READ_ONLY_WORKFLOWS:
                self.assertEqual(perms, {"contents": "read"}, f"{fname} must keep minimal read-only permissions")
            if fname in STATE_WRITING_WORKFLOWS:
                self.assertEqual(perms, {"contents": "write"}, f"{fname} must request only contents: write")
                conc = doc.get("concurrency") or {}
                self.assertEqual(conc.get("group"), "qvideo-automation-lite-state")
                self.assertIs(conc.get("cancel-in-progress"), False)

            jobs = doc.get("jobs") or {}
            self.assertTrue(jobs)
            for job_name, job in jobs.items():
                self.assertIn("timeout-minutes", job, f"Job {job_name} in {fname} missing timeout-minutes")
                self.assertLessEqual(int(job["timeout-minutes"]), 20)
                for step in job.get("steps") or []:
                    run_script = step.get("run") or ""
                    self.assertNotIn(
                        "${{ inputs.",
                        run_script,
                        f"Direct inputs interpolation in shell run block in {fname} (use env: instead)",
                    )

    def test_dependencies_are_strictly_pinned(self):
        req_lines = [
            line.strip()
            for line in (ROOT / "requirements.txt").read_text("utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertGreaterEqual(len(req_lines), 3)
        for line in req_lines:
            self.assertIn("==", line, f"Dependency not pinned with == in requirements.txt: {line}")

    def test_repository_secret_and_production_leak_scan(self):
        self_path = Path(__file__).resolve()
        for path in ROOT.rglob("*"):
            if any(part in SCAN_EXCLUDED_DIRS for part in path.parts):
                continue
            if not path.is_file() or path.resolve() == self_path:
                continue
            if path.suffix.lower() not in SCAN_TEXT_EXTENSIONS:
                continue
            if path.stat().st_size > 2_000_000:
                continue
            content = path.read_text("utf-8", errors="ignore")
            for pattern, label in FORBIDDEN_PATTERNS:
                self.assertIsNone(
                    re.search(pattern, content),
                    f"Security audit failed: found {label} in {path.relative_to(ROOT)}",
                )

        # Ensure no accidental secret/database files exist inside the tracked repository
        for forbidden_glob in ("*.sqlite3", ".env", "credentials/*"):
            matches = [p for p in ROOT.glob(forbidden_glob) if not any(part in SCAN_EXCLUDED_DIRS for part in p.parts)]
            self.assertEqual(matches, [], f"Forbidden runtime/secret file found: {matches}")


if __name__ == "__main__":
    unittest.main()
