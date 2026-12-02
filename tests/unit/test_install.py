"""Tests for install.sh: copy the skill into a skills folder, with a fingerprint.

install.sh [--force] [DEST] copies research-compendium/ to DEST/research-compendium
and records the copy's sha256 in DEST/.research-compendium-deploy. A later
install refuses (exit 1, naming the files) when the installed copy no longer
matches the record, unless --force.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
INSTALL = REPO / "install.sh"
SKILL = REPO / "research-compendium"
RECORD = ".research-compendium-deploy"
SKIPPED_DIRS = {"__pycache__"}
SKIPPED_FILES = {".DS_Store"}


def bash_cmd() -> str:
    """COMPENDIUM_TEST_BASH (macOS CI sets /bin/bash 3.2), else bash on PATH."""
    return os.environ.get("COMPENDIUM_TEST_BASH") or "bash"


def tree_files(root: Path) -> list[str]:
    """The files a fingerprint covers, as './relative/path', in C-locale order."""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIPPED_DIRS]
        for name in filenames:
            if name in SKIPPED_FILES:
                continue
            rel = os.path.relpath(os.path.join(dirpath, name), root)
            out.append("./" + rel.replace(os.sep, "/"))
    return sorted(out, key=lambda s: s.encode())


def fingerprint(root: Path) -> str:
    """sha256 of the 'HASH  PATH' list (sha256sum format), one line per file."""
    lines = "".join(
        hashlib.sha256((root / rel).read_bytes()).hexdigest() + "  " + rel + "\n"
        for rel in tree_files(root))
    return hashlib.sha256(lines.encode()).hexdigest()


def run(*args: str, home: Path | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    if home is not None:
        env["HOME"] = str(home)
    return subprocess.run([bash_cmd(), str(INSTALL), *args], capture_output=True,
                          text=True, env=env, cwd=str(REPO))


class InstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # A space in the path: every path in install.sh must be quoted.
        self.dest = Path(tmp.name) / "skills dir"
        self.installed = self.dest / "research-compendium"
        self.record = self.dest / RECORD

    def install(self, *args: str) -> subprocess.CompletedProcess:
        return run(*args, str(self.dest))

    def assertOk(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_fresh_install_copies_files_and_writes_record(self):
        self.assertOk(self.install())
        self.assertTrue((self.installed / "SKILL.md").is_file())
        self.assertTrue((self.installed / "scripts" / "compendium.py").is_file())
        self.assertEqual(tree_files(self.installed), tree_files(SKILL))
        self.assertFalse(list(self.installed.rglob("__pycache__")))
        text = self.record.read_text()
        self.assertIn("tree " + fingerprint(SKILL), text.splitlines())
        self.assertEqual(fingerprint(self.installed), fingerprint(SKILL))

    def test_scripts_stay_executable_when_source_is(self):
        self.assertOk(self.install())
        for rel in tree_files(SKILL):
            if os.access(SKILL / rel, os.X_OK):
                self.assertTrue(os.access(self.installed / rel, os.X_OK), rel)

    def test_reinstall_unchanged_succeeds(self):
        self.assertOk(self.install())
        self.assertOk(self.install())
        self.assertEqual(fingerprint(self.installed), fingerprint(SKILL))

    def test_pycache_in_installed_copy_is_not_a_change(self):
        self.assertOk(self.install())
        cache = self.installed / "scripts" / "__pycache__"
        cache.mkdir(exist_ok=True)
        (cache / "x.cpython-39.pyc").write_bytes(b"\0")
        self.assertOk(self.install())

    def test_locally_modified_file_refuses_and_lists_it(self):
        self.assertOk(self.install())
        skill_md = self.installed / "SKILL.md"
        skill_md.write_text(skill_md.read_text() + "\nlocal edit\n")
        proc = self.install()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("SKILL.md", proc.stderr)
        self.assertIn("--force", proc.stderr)
        self.assertIn("local edit", skill_md.read_text())

    def test_added_and_removed_files_are_listed(self):
        self.assertOk(self.install())
        (self.installed / "notes.txt").write_text("mine\n")
        (self.installed / "references" / "ci.md").unlink()
        proc = self.install()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("notes.txt", proc.stderr)
        self.assertIn("references/ci.md", proc.stderr)
        self.assertTrue((self.installed / "notes.txt").exists())

    def test_force_overwrites_local_changes(self):
        self.assertOk(self.install())
        (self.installed / "SKILL.md").write_text("changed\n")
        (self.installed / "notes.txt").write_text("mine\n")
        self.assertOk(self.install("--force"))
        self.assertEqual(fingerprint(self.installed), fingerprint(SKILL))
        self.assertFalse((self.installed / "notes.txt").exists())
        self.assertIn("tree " + fingerprint(SKILL), self.record.read_text().splitlines())

    def test_existing_copy_without_record_refuses(self):
        self.installed.mkdir(parents=True)
        (self.installed / "SKILL.md").write_text("someone else's\n")
        proc = self.install()
        self.assertEqual(proc.returncode, 1)
        self.assertIn(RECORD, proc.stderr)
        self.assertEqual((self.installed / "SKILL.md").read_text(), "someone else's\n")
        self.assertOk(self.install("--force"))
        self.assertEqual(fingerprint(self.installed), fingerprint(SKILL))

    def test_default_dest_is_claude_user_skills(self):
        home = self.dest.parent / "home dir"
        home.mkdir()
        self.assertOk(run(home=home))
        self.assertTrue((home / ".claude" / "skills" / "research-compendium" / "SKILL.md").is_file())
        self.assertTrue((home / ".claude" / "skills" / RECORD).is_file())

    def test_usage_errors(self):
        for args in (["--bogus"], ["a", "b"]):
            proc = run(*args)
            self.assertEqual(proc.returncode, 2, args)
            self.assertIn("usage", proc.stderr.lower())
        proc = run("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("usage", proc.stdout.lower())


if __name__ == "__main__":
    unittest.main()
