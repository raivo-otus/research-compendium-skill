"""Read-only git queries for the audit.

The audit runs on projects that are not ours to change, so every command
here only reads (rev-parse, ls-files, log, check-ignore). Each runs with
``--no-optional-locks`` and ``GIT_OPTIONAL_LOCKS=0``, so git does not even
refresh the index's stat cache, and with fsmonitor off, so no daemon starts.
Paths are relative to the directory given, which may be a subfolder of the
repository.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import List, NamedTuple, Optional, Sequence

# Exit status of check-ignore for "no rule matches".
_NOT_IGNORED = 1


class GitError(Exception):
    """git is not installed, or a git command failed."""


class GitNotFound(GitError):
    """git is not installed (not on PATH)."""


class IgnoreMatch(NamedTuple):
    """The rule that decides whether a path is ignored."""
    source: str   # the file it is in: a .gitignore, or .git/info/exclude
    pattern: str  # as written; a leading ! re-includes the path

    @property
    def ignores(self) -> bool:
        return not self.pattern.startswith("!")

    @property
    def from_gitignore(self) -> bool:
        return os.path.basename(self.source) == ".gitignore"


def _env() -> dict:
    # GIT_DIR, GIT_INDEX_FILE and the like (set, for one, inside git hooks)
    # would point the commands at another repository.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", LC_ALL="C", LANGUAGE="C")
    return env


def _failure(args: Sequence[str], r: subprocess.CompletedProcess) -> GitError:
    lines = [ln.strip() for ln in r.stderr.decode("utf-8", "replace").splitlines() if ln.strip()]
    # git's complaint, not the hint lines it prints after it.
    main = [ln for ln in lines if ln.startswith(("fatal:", "error:"))] or lines[-1:]
    return GitError("git %s failed: %s" % (args[0], main[0] if main else "exit %d" % r.returncode))


def _git(path: Path, args: Sequence[str], ok: Sequence[int] = (0,),
         config: Sequence[str] = (), stdin: bytes = b"") -> subprocess.CompletedProcess:
    opts = ["core.fsmonitor=false", "core.quotePath=false"] + list(config)
    cmd = ["git", "--no-optional-locks", "-C", str(path)]
    for opt in opts:
        cmd += ["-c", opt]
    try:
        r = subprocess.run(cmd + list(args), capture_output=True, env=_env(), input=stdin)
    except FileNotFoundError:
        raise GitNotFound("git was not found on PATH")
    except OSError as e:
        raise GitError("git could not be run: %s" % e)
    if r.returncode not in ok:
        raise _failure(args, r)
    return r


def _names(out: bytes) -> List[str]:
    """NUL-separated paths (``-z``), without empties or repeats, in order."""
    seen = {}
    for raw in out.split(b"\0"):
        name = raw.strip(b"\n").decode("utf-8", "surrogateescape")
        if name:
            seen.setdefault(name, None)
    return list(seen)


def is_git_repo(path: Path) -> bool:
    """True inside a git work tree. Raises GitError when git is missing or
    fails for another reason than "not a git repository" (for example a
    repository owned by another user)."""
    args = ["rev-parse", "--is-inside-work-tree"]
    r = _git(path, args, ok=(0, 128))
    if r.returncode == 0:
        return r.stdout.strip() == b"true"
    if b"not a git repository" in r.stderr:
        return False
    raise _failure(args, r)


def tracked_files(path: Path, pathspecs: Sequence[str]) -> List[str]:
    """Paths in the index (tracked or staged) under ``pathspecs``."""
    return _names(_git(path, ["ls-files", "-z", "--"] + list(pathspecs)).stdout)


def files_in_history(path: Path, pathspecs: Sequence[str]) -> List[str]:
    """Every path under ``pathspecs`` that any commit reachable from any ref
    added, changed or deleted, unique. Renames count as both names."""
    r = _git(path, ["log", "--all", "--no-renames", "--relative", "--name-only",
                    "--format=", "-z", "--"] + list(pathspecs))
    return _names(r.stdout)


def ignore_match(path: Path, rel: str) -> Optional[IgnoreMatch]:
    """The rule that decides whether ``rel`` (which need not exist) is
    ignored, or None when no rule matches. The user's global excludes file
    is left out (it protects no one else's clone); a match can still come
    from .git/info/exclude, which is not shared either: see
    ``IgnoreMatch.from_gitignore``. ``rel`` must not go through a symbolic
    link (git refuses)."""
    r = _git(path, ["check-ignore", "-v", "-n", "-z", "--stdin", "--no-index"],
             ok=(0, _NOT_IGNORED), config=["core.excludesFile=" + os.devnull],
             stdin=rel.encode("utf-8", "surrogateescape") + b"\0")
    fields = r.stdout.decode("utf-8", "surrogateescape").split("\0")
    if len(fields) < 3 or not fields[0]:
        return None
    return IgnoreMatch(source=fields[0], pattern=fields[2])


def is_ignored(path: Path, rel: str) -> bool:
    """Whether the project's own .gitignore files ignore ``rel``."""
    m = ignore_match(path, rel)
    return m is not None and m.from_gitignore and m.ignores
