"""Tests for tools/leak_check.py.

Fixtures that must match are built by concatenation so that
`leak_check.py --tree` stays clean on this file.
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from leak_check import GENERIC_RULES, build_rules, load_denylist, scan_text

AT, HOME, USERS, PROJ = "@", "/ho" + "me/", "/Us" + "ers/", "project_" + "2001234"
TOOL = Path(__file__).resolve().parents[2] / "tools" / "leak_check.py"


def rules(terms=()):
    return build_rules(list(terms))


def git(cwd, *args):
    subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-c", "user.name=t",
         "-c", "user.email=t" + AT + "example.org", *args],
        cwd=str(cwd), check=True, capture_output=True)


def run_tool(cwd, *args):
    return subprocess.run([sys.executable, str(TOOL), *args], cwd=str(cwd),
                          capture_output=True, text=True)


class GenericRules(unittest.TestCase):
    def test_rule_keys(self):
        self.assertEqual(
            set(GENERIC_RULES),
            {"email", "home_path", "csc_project", "github_token", "aws_key", "private_key"})

    def test_email_flagged_but_placeholders_allowed(self):
        hits = scan_text("mail jane" + AT + "uni-x.fi\nx@example.org\nnoreply@anthropic.com",
                         "f", rules())
        self.assertEqual([h.rule for h in hits], ["email"])

    def test_github_noreply_allowed(self):
        text = "123+someone" + AT + "users.noreply.github.com\na" + AT + "example.com\nb" + AT + "example.net"
        self.assertEqual(scan_text(text, "f", rules()), [])

    def test_home_paths(self):
        hits = scan_text(HOME + "alice/a\n" + USERS + "bob/b\n/home/<user>/c", "f", rules())
        self.assertEqual(len(hits), 2)

    def test_csc_project_number(self):
        self.assertEqual(
            len(scan_text("--account=" + PROJ + "\nproject_<number>", "f", rules())), 1)

    def test_token_key_rules(self):
        text = "\n".join([
            "ghp" + "_" + "a" * 36,
            "AK" + "IA" + "A" * 16,
            "-----BEGIN RSA PRIV" + "ATE KEY-----",
        ])
        self.assertEqual([h.rule for h in scan_text(text, "f", rules())],
                         ["github_token", "aws_key", "private_key"])

    def test_hit_has_line_number_and_masked_excerpt(self):
        hit = scan_text("ok\nmail jane" + AT + "uni-x.fi", "f", rules())[0]
        self.assertEqual((hit.path, hit.line), ("f", 2))
        self.assertNotIn("jane" + AT + "uni-x.fi", hit.excerpt)
        self.assertTrue(hit.excerpt.startswith("ja"))
        self.assertTrue(hit.excerpt.endswith("fi"))


class Denylist(unittest.TestCase):
    def test_case_insensitive(self):
        hits = scan_text("see secretcohort data", "f", rules(["SecretCohort"]))
        self.assertEqual([h.rule for h in hits], ["denylist"])

    def test_whole_word_only(self):
        self.assertEqual(scan_text("a basket of bask", "f", rules(["ask"])), [])

    def test_allow_marker(self):
        text = "jane" + AT + "uni-x.fi  # leak-check: allow"
        self.assertEqual(scan_text(text, "f", rules()), [])

    def test_load_skips_comments_and_blanks(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "dl"
            p.write_text("# comment\n\nalpha\n  beta  \n")
            self.assertEqual(load_denylist(p), ["alpha", "beta"])

    def test_missing_file_is_empty(self):
        self.assertEqual(load_denylist(Path("/nonexistent/denylist")), [])


class GitModes(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name) / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        self.denylist = Path(self._tmp.name) / "denylist"
        self.denylist.write_text("SecretCohort\n")

    def test_staged_mode_blocks_commit(self):
        (self.repo / "a.txt").write_text("about SecretCohort\n")
        git(self.repo, "add", "a.txt")
        r = run_tool(self.repo, "--staged", "--denylist", str(self.denylist))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("a.txt:1: denylist:", r.stdout)
        self.assertNotIn("SecretCohort", r.stdout)

    def test_staged_mode_clean(self):
        (self.repo / "a.txt").write_text("nothing here\n")
        git(self.repo, "add", "a.txt")
        r = run_tool(self.repo, "--staged", "--denylist", str(self.denylist))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_tree_mode_skips_binary(self):
        (self.repo / "b.bin").write_bytes(b"\0SecretCohort")
        (self.repo / "a.txt").write_text("fine\n")
        git(self.repo, "add", "-A")
        r = run_tool(self.repo, "--tree", "--denylist", str(self.denylist))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_tree_mode_finds_term(self):
        (self.repo / "a.txt").write_text("x\nSecretCohort\n")
        git(self.repo, "add", "-A")
        r = run_tool(self.repo, "--tree", "--denylist", str(self.denylist))
        self.assertEqual(r.returncode, 1)
        self.assertIn("a.txt:2: denylist:", r.stdout)

    def test_no_denylist_flag(self):
        (self.repo / "a.txt").write_text("SecretCohort\n")
        git(self.repo, "add", "-A")
        r = run_tool(self.repo, "--tree", "--no-denylist")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_history_mode_finds_removed_content(self):
        f = self.repo / "a.txt"
        f.write_text("SecretCohort\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "add")
        f.write_text("clean\n")
        git(self.repo, "commit", "-q", "-am", "remove")
        r = run_tool(self.repo, "--history", "--denylist", str(self.denylist))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_history_mode_scans_commit_messages(self):
        (self.repo / "a.txt").write_text("clean\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "about SecretCohort")
        r = run_tool(self.repo, "--history", "--denylist", str(self.denylist))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("message", r.stdout)

    def test_diff_prefix_config_does_not_hide_hits(self):
        git(self.repo, "config", "diff.noprefix", "true")
        git(self.repo, "config", "diff.mnemonicPrefix", "true")
        (self.repo / "a.txt").write_text("SecretCohort\n")
        git(self.repo, "add", "-A")
        r = run_tool(self.repo, "--staged", "--denylist", str(self.denylist))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("a.txt:1:", r.stdout)
        git(self.repo, "commit", "-q", "-m", "add")
        r = run_tool(self.repo, "--history", "--denylist", str(self.denylist))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_content_line_like_header_is_scanned_as_content(self):
        (self.repo / "a.txt").write_text("++ not a header\nSecretCohort\n")
        git(self.repo, "add", "-A")
        r = run_tool(self.repo, "--staged", "--denylist", str(self.denylist))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("a.txt:2: denylist:", r.stdout)

    def test_non_repo_is_error(self):
        with tempfile.TemporaryDirectory() as d:
            for mode in ("--staged", "--tree", "--history"):
                r = run_tool(d, mode, "--no-denylist")
                self.assertEqual(r.returncode, 2, mode + r.stdout + r.stderr)
                self.assertIn("error", r.stderr)

    def test_explicit_missing_denylist_is_error(self):
        r = run_tool(self.repo, "--tree", "--denylist", "/nonexistent")
        self.assertEqual(r.returncode, 2)

    def test_default_missing_denylist_is_tolerated(self):
        (self.repo / "a.txt").write_text("fine\n")
        git(self.repo, "add", "-A")
        self.assertEqual(run_tool(self.repo, "--tree").returncode, 0)

    def test_history_mode_empty_repo_is_clean(self):
        r = run_tool(self.repo, "--history", "--denylist", str(self.denylist))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
