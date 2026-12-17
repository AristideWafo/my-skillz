#!/usr/bin/env python3
"""Tests for the agent generator and the installer."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_agents  # noqa: E402
import install  # noqa: E402


class BuildAgentsTests(unittest.TestCase):
    def test_generated_files_are_current(self) -> None:
        self.assertEqual(build_agents.stale(), [])

    def test_render_maps_mode_and_skills(self) -> None:
        text = "---\nname: a\ndescription: d\npermissionMode: plan\nskills:\n  - s\n---\n\nBody.\n"
        output = build_agents.render(text)
        self.assertIn('sandbox_mode = "read-only"', output)
        self.assertIn("Body.\n\nUse the s skill.", output)


class InstallTests(unittest.TestCase):
    def run_install(self, home: Path, *flags: str) -> int:
        with redirect_stdout(io.StringIO()):
            return install.main(["--home", str(home), *flags])

    def test_dry_run_then_apply_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            self.assertEqual(self.run_install(home), 0)
            self.assertEqual(list(home.iterdir()), [])
            for _ in range(2):
                self.assertEqual(self.run_install(home, "--yes"), 0)
            self.assertTrue((home / ".claude" / "agents" / "software-reviewer.md").is_file())
            self.assertTrue((home / ".agents" / "skills" / "docker-builder" / "SKILL.md").is_file())

    def test_never_replaces_real_files_or_writes_through_linked_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary) / "home"
            other = Path(temporary) / "other"
            other.mkdir()
            (home / ".claude" / "agents").mkdir(parents=True)
            (home / ".agents").mkdir()
            (home / ".agents" / "skills").symlink_to(other, target_is_directory=True)
            self.assertEqual(self.run_install(home, "--yes"), 1)
            self.assertFalse((home / ".claude" / "agents").is_symlink())
            self.assertEqual(list(other.iterdir()), [])

    def test_never_replaces_a_foreign_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary) / "home"
            (home / ".claude").mkdir(parents=True)
            link = home / ".claude" / "agents"
            link.symlink_to(Path(temporary) / "dotfiles")
            self.assertEqual(self.run_install(home, "--yes"), 1)
            self.assertEqual(link.readlink(), Path(temporary) / "dotfiles")


if __name__ == "__main__":
    unittest.main()
