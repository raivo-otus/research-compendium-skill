#!/usr/bin/env python3
"""Leak guard: block personal details from entering this public repository.

Usage: leak_check.py (--staged | --tree | --history) [--denylist PATH | --no-denylist]

Exit 0 when clean, 2 on errors (git failure, missing explicit denylist), 1 with one line per hit: PATH:LINE: RULE: <masked excerpt>.
Lines containing the allow marker are skipped. Python 3.9+, standard library only.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ALLOW_MARKER = "leak-check: allow"

# Generic rules (no private terms). The email rule's optional [nrt] prefix
# tolerates a backslash escape (n, r or t) glued to a noreply address in source.
# The home-path rule is split so this file holds no literal home directory prefix.
GENERIC_RULES = {
    "email": (
        r"(?<![A-Za-z0-9._%+-])(?![nrt]?noreply)[A-Za-z0-9._%+-]+@"
        r"(?!(?:users\.noreply\.github\.com|example\.(?:org|com|net))(?![A-Za-z0-9-]))"
        r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"
    ),
    "home_path": r"(?:/ho" r"me|/Us" r"ers)/(?![<${])[A-Za-z0-9_.-]+/",
    "csc_project": r"project_\d{5,}",
    "github_token": r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{20,})",
    "aws_key": r"\bAKIA[0-9A-Z]{16}\b",
    "private_key": r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----",
}


@dataclass
class Hit:
    path: str
    line: int
    rule: str
    excerpt: str

    def format(self) -> str:
        return f"{self.path}:{self.line}: {self.rule}: {self.excerpt}"


def mask(text: str) -> str:
    """Keep the first and last two characters; short strings are fully masked."""
    if len(text) <= 6:
        return "*" * len(text)
    return text[:2] + "*" * (len(text) - 4) + text[-2:]


def load_denylist(path: Path) -> list:
    """Terms from a file; blank lines and lines starting with # are ignored."""
    try:
        raw = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    terms = []
    for line in raw:
        line = line.strip()
        if line and not line.startswith("#"):
            terms.append(line)
    return terms


def build_rules(terms: list) -> dict:
    """Compile the generic rules plus one case-insensitive whole-word denylist rule."""
    rules = {name: re.compile(p, re.IGNORECASE if name == "email" else 0)
             for name, p in GENERIC_RULES.items()}
    if terms:
        alt = "|".join(re.escape(t) for t in sorted(set(terms), key=len, reverse=True))
        rules["denylist"] = re.compile(r"(?<!\w)(?:" + alt + r")(?!\w)", re.IGNORECASE)
    return rules


def scan_text(text: str, path: str, rules: dict, first_line: int = 1) -> list:
    hits = []
    for offset, line in enumerate(text.splitlines()):
        if ALLOW_MARKER in line:
            continue
        for name, pattern in rules.items():
            for m in pattern.finditer(line):
                hits.append(Hit(path, first_line + offset, name, mask(m.group(0))))
    return hits


class GitError(Exception):
    """A git command failed; reported on stderr with exit status 2."""


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-c", "core.quotepath=off", *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def _git_ok(*args: str) -> str:
    r = _git(*args)
    if r.returncode != 0:
        raise GitError("git " + " ".join(args[:2]) + " failed: " + (r.stderr.strip() or "no output"))
    return r.stdout


# Fixed prefixes so user config (diff.noprefix, diff.mnemonicPrefix) cannot change headers.
_DIFF_OPTS = ("-U0", "--no-color", "--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/")


def _scan_patch(patch: str, rules: dict, prefix: str = "") -> list:
    """Scan added lines of a -U0 unified diff.

    File headers (--- / +++) are only recognised between a "diff --git" line and
    the first hunk, so content lines that look like headers are scanned as content.
    """
    hits, path, lineno, in_header = [], None, 0, False
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            in_header, path = True, None
        elif in_header:
            if line.startswith("+++ "):
                path = line[6:] if line.startswith("+++ b/") else None
            elif line.startswith("@@"):
                in_header = False
        if in_header:
            continue
        if line.startswith("@@"):
            m = re.match(r"@@ -\S+ \+(\d+)", line)
            lineno = int(m.group(1)) if m else 0
        elif line.startswith("+") and path is not None:
            hits += scan_text(line[1:], prefix + path, rules, first_line=lineno)
            lineno += 1
    return hits


def scan_staged(rules: dict) -> list:
    return _scan_patch(_git_ok("diff", "--cached", *_DIFF_OPTS), rules)


def scan_tree(rules: dict) -> list:
    hits = []
    for rel in _git_ok("ls-files").splitlines():
        try:
            data = Path(rel).read_bytes()
        except OSError:
            continue
        if b"\0" in data:
            continue
        hits += scan_text(data.decode("utf-8", errors="replace"), rel, rules)
    return hits


def scan_history(rules: dict) -> list:
    _git_ok("rev-parse", "--git-dir")
    if _git("rev-parse", "--verify", "-q", "HEAD").returncode != 0 and \
            not _git_ok("for-each-ref", "--count=1").strip():
        return []  # no commits yet: nothing to scan
    hits = []
    for entry in _git_ok("log", "--all", "--no-color", "--format=%H%x00%B%x01").split("\x01"):
        entry = entry.strip("\n")
        if "\x00" not in entry:
            continue
        sha, body = entry.split("\x00", 1)
        hits += scan_text(body, f"{sha[:8]}:message", rules)
    out = _git_ok("log", "--all", "-p", *_DIFF_OPTS, "--format=%x02%H")
    for chunk in out.split("\x02"):
        if not chunk.strip():
            continue
        sha, _, patch = chunk.partition("\n")
        hits += _scan_patch(patch, rules, prefix=sha[:8] + ":")
    return hits


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--staged", action="store_true", help="scan added lines in the index")
    mode.add_argument("--tree", action="store_true", help="scan all tracked files")
    mode.add_argument("--history", action="store_true", help="scan all commits and messages")
    dl = ap.add_mutually_exclusive_group()
    dl.add_argument("--denylist", type=Path, help="denylist file (default: .leak-denylist at repo root)")
    dl.add_argument("--no-denylist", action="store_true", help="generic rules only")
    args = ap.parse_args(argv)

    try:
        terms = []
        if not args.no_denylist:
            path = args.denylist
            if path is None:
                top = _git("rev-parse", "--show-toplevel").stdout.strip()
                path = Path(top or ".") / ".leak-denylist"
            elif not path.is_file():
                raise GitError(f"denylist not found: {path}")
            terms = load_denylist(path)
        rules = build_rules(terms)
        scan = scan_staged if args.staged else scan_tree if args.tree else scan_history
        hits = scan(rules)
    except GitError as e:
        print(f"leak_check: error: {e}", file=sys.stderr)
        return 2
    for h in hits:
        print(h.format())
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
