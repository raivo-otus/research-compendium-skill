"""``audit``: check a compendium, scaffolded or adopted, against the model.

The checks follow the design's compendium model (layout by size, data rules,
environment rules). They are deterministic and strictly read-only: files
are only read, and git only through :mod:`gitinfo`. Every finding has a code
(see FINDING_CODES), a severity, a message, a fix and the path it is about,
relative to the project root. references/auditing.md explains each code.
"""
from __future__ import annotations

import os
import re
import shlex
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

from . import gitinfo
from .description import SIZE_FIELD, decode_description, parse_dcf, parse_pkg_list
# _strip_noise blanks Nix comments and strings, so brackets and semicolons
# in them cannot confuse the binding scanner below.
from .nixenv import _strip_noise, env_shape, r_to_nix, read_rpkgs
from .sizes import DEV_ONLY, SIZES, required_files, size_index

GUIDE = "references/auditing.md"

FINDING_CODES: Dict[str, str] = {
    "NOT_GIT": "info",
    "SIZE_UNDECLARED": "info",
    "SIZE_MISSING_FILES": "error",
    "SIZE_EXTRA": "warning",
    "DATA_TRACKED": "error",
    "DATA_IN_HISTORY": "error",
    "DATA_RAW_SCRIPT_UNTRACKED": "warning",
    "GITIGNORE_DATA": "error",
    "SITE_ENV_TRACKED": "error",
    "ENV_NO_DEFAULT_NIX": "error",
    "ENV_DEFAULT_SHAPE": "error",
    "ENV_NO_SHELL_NIX": "error",
    "ENV_SHELL_NIX_SELECT": "error",
    "ENV_SINGLE_SHELL": "warning",
    "ENV_RENV": "warning",
    "ENV_FLAKE_ONLY": "warning",
    "PKG_MISSING_IN_NIX": "error",
    "PKG_MISSING_IN_DESCRIPTION": "warning",
    "PKG_INSTALL_CALLS": "warning",
    "CONTAINER_MISSING": "error",
    "CONTAINER_OWN_PKGS": "error",
    "CONTAINER_DATA": "error",
    "STORE_YAML_MISSING": "error",
    "STORE_YAML_MISMATCH": "error",
    "NOTEBOOK_STORE_PATH": "warning",
    "HPC_WITHOUT_LARGE": "error",
}

# Packages that come with R itself. Only the base ones: nixpkgs builds R
# --without-recommended-packages, and the shell uses pkgs.R plus rpkgs (no
# rWrapper), so a recommended package (Matrix, MASS, survival, ...) loads only
# when rpkgs lists it, like any other package.
R_BASE_PACKAGES = frozenset({
    "base", "compiler", "datasets", "graphics", "grDevices", "grid", "methods",
    "parallel", "splines", "stats", "stats4", "tcltk", "tools", "utils",
})

SITE_ENV = "hpc/site.env"
_DATA_DIRS = ("data", "data-raw")
# Each data folder, a path in it that must be ignored, and the rules that do it.
_DATA_PROBES = (
    ("data", "data/x.rds", "/data"),
    ("data-raw", "data-raw/x.csv", "/data-raw/*, !/data-raw/*.R, !/data-raw/README.md "
                                   "and !/data-raw/MANIFEST*"),
)
# Files that keep a folder in git and hold no data (ruling R33).
_KEEP_FILES = (".gitkeep", ".keep", ".gitignore")
# More findings of one kind than this are summed up in one last finding.
_MAX_PER_CODE = 20
# Missing files that a check of their own reports, so they are not reported twice.
_OWN_CHECK = {"default.nix", "shell.nix", "container.nix", "_targets.yaml",
              "analysis/_targets.yaml"}
# Where R code that could install packages lives (spec: never install from R).
_CODE_DIRS = ("R", "analysis", "data-raw", "manuscript")
_CODE_SUFFIXES = (".R", ".r", ".qmd", ".Rmd", ".rmd")
_INSTALL_CALL = re.compile(
    r"\binstall\.packages\s*\(|\brenv::|\bpak::|\bremotes::install_"
    r"|\bBiocManager::install\b|\bdevtools::install")
# container.nix: a path that puts data, or the whole project, into the image.
_CONTAINER_DATA_REF = re.compile(r"(?<![\w.~/-])\./(?:data(?:-raw)?(?![\w.-])|\.(?![\w.]))")
_STORE_ARG = re.compile(r"\bstore\s*=(?!=)")
_TAR_CALL = re.compile(r"\b(tar_\w+)\s*\(")
_STORE_LITERAL = re.compile(r"(?<![\w.])_targets(?![\w.])")
_STRING = re.compile(r'"((?:\\.|[^"\\\n])*)"|\'((?:\\.|[^\'\\\n])*)\'')
_CHUNK_START = re.compile(r"^\s*(`{3,})\s*\{\s*[rR]\b")
# default.nix without markers: inside the rpkgs binding, a package bound in
# default.nix itself (`inherit somepkg;`, a patched copy) and the list form
# `with pkgs.rPackages; [ a b ]` count too.
_BARE_INHERIT = re.compile(r"\binherit(?![\w'-])(?!\s*\()([^;]*);")
_WITH_RPACKAGES = re.compile(r"\bwith\s+(?:[\w'-]+\.)*rPackages\s*;\s*\[([^\]]*)\]")
_NIX_NAME = re.compile(r"^[A-Za-z_][\w'-]*$")
# What may follow the `;` that ends a binding in a let or attribute set.
_NEXT_BINDING = re.compile(r"\s*(?:[A-Za-z_][\w'-]*\s*=(?!=)|inherit\b|in\b|\}|$)")
# The default.nix contract (spec 5.5): shell.nix, container.nix and the
# compendium tools rely on it.
_SHAPE = ("a function { system ? builtins.currentSystem }: returning "
          "{ pkgs, rpkgs, devOnly, system_packages, shell }")
_DEFAULT_EXPORTS = ("pkgs", "rpkgs", "devOnly", "system_packages", "shell")
# A default.nix that only hands on what flake.nix defines.
_FLAKE_WRAPPER = re.compile(r"flake-compat|\bgetFlake\b|\bdefaultNix\b|\bshellNix\b"
                            r"|\./flake\.nix\b")
# A synthetic-data script, by name (the template's is make_synthetic.R).
# Not "sample": in this field it names biological samples as often as a
# sample dataset.
_SYNTHETIC = re.compile(r"(?i)synth|simul|fake|dummy|toy|mock")


@dataclass
class Finding:
    code: str
    severity: str  # "error" | "warning" | "info"
    message: str
    fix: str
    path: Optional[str] = None


@dataclass
class AuditReport:
    size: str
    size_source: str  # "declared" | "inferred"
    findings: List[Finding] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(f.severity == "error" for f in self.findings)

    def as_dict(self) -> dict:
        return {"size": self.size, "size_source": self.size_source,
                "findings": [asdict(f) for f in self.findings]}


def _finding(code: str, message: str, fix: str, path: Optional[str] = None) -> Finding:
    return Finding(code, FINDING_CODES[code], message, fix, path)


@dataclass
class _GitFacts:
    """What git says, fact by fact: a fact git could not give is None, with
    the reason in ``errors`` ("repo" when git would not read the repository
    at all), so one failure costs only the checks that need that fact."""
    # Tracked paths under data/ and data-raw/, hpc/site.env and DESCRIPTION.
    tracked: Optional[List[str]] = None
    # Paths under data/ and data-raw/ in any commit.
    history: Optional[List[str]] = None
    # Data folder -> whether the project's .gitignore files ignore its probe.
    # A folder missing here is decided by reading the .gitignore files.
    ignored: Dict[str, bool] = field(default_factory=dict)
    errors: Dict[str, str] = field(default_factory=dict)


@dataclass
class _Project:
    root: Path
    size: str
    size_source: str
    declared: Optional[str]
    dcf: Optional[Dict[str, str]]
    git: Optional[_GitFacts]
    # DESCRIPTION: "ok", "missing" or "unreadable" (desc_reason says why).
    desc_state: str = "ok"
    desc_reason: str = ""

    def read(self, rel: str) -> Optional[str]:
        return _read(self.root / rel)

    def has(self, rel: str) -> bool:
        """A file, or (``rel`` ending in ``/``) a folder, exists."""
        p = self.root / rel
        return p.is_dir() if rel.endswith("/") else p.is_file()


class _Unreadable(Exception):
    """A file exists but cannot be read."""


def _read_checked(path: Path) -> Optional[str]:
    """The file's text, None when it does not exist; raises _Unreadable when
    it exists but cannot be read."""
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise _Unreadable(e.strerror or type(e).__name__)


def _read(path: Path) -> Optional[str]:
    try:
        return _read_checked(path)
    except _Unreadable:
        return None


_ABS_PATH = re.compile(r"(?<![\w.~-])/[^\s'\"`]+")


def _redact(message: str, root: Path) -> str:
    """git's messages name directories; findings never carry an absolute path.
    The project root becomes ".", any other absolute path "<path>"."""
    for absolute in sorted({str(root.resolve()), str(root.absolute())}, key=len, reverse=True):
        message = message.replace(absolute, ".")
    return _ABS_PATH.sub("<path>", message)


def infer_size(path: Path) -> str:
    """large with a _targets.R, medium with any R/*.R, else small."""
    root = Path(path)
    if (root / "_targets.R").is_file():
        return "large"
    if any(p.is_file() for p in (root / "R").glob("*.R")):
        return "medium"
    return "small"


def _capped(paths: List[str], make, summary) -> List[Finding]:
    out = [make(p) for p in paths[:_MAX_PER_CODE]]
    if len(paths) > _MAX_PER_CODE:
        out.append(summary(len(paths) - _MAX_PER_CODE))
    return out


# --- git ---------------------------------------------------------------------

def _probe(root: Path, folder: str, probe: str) -> Tuple[str, bool]:
    """The path whose ignore status stands for a data folder, and whether it
    is the folder itself as a symbolic link: git does not look through a
    link, and a rule ending in / (a folder rule) never matches one."""
    if (root / folder).is_symlink():
        return folder, True
    return probe, False


def _git_facts(root: Path) -> Tuple[Optional[_GitFacts], Optional[Finding]]:
    skipped = "so tracked files and history were not checked"
    try:
        if not gitinfo.is_git_repo(root):
            return None, _finding(
                "NOT_GIT", "The project is not a git repository, %s." % skipped,
                "Run git init and commit the code; .gitignore keeps the data out of git.")
    except gitinfo.GitNotFound as e:
        return None, _finding("NOT_GIT", "%s, %s." % (e, skipped),
                              "Install git, then audit again.")
    except gitinfo.GitError as e:
        # A repository git will not read (another user's, or damaged): the
        # git checks fail, which is not the same as there being no git.
        return _GitFacts(errors={"repo": _redact(str(e), root)}), None
    facts = _GitFacts()
    try:
        facts.tracked = gitinfo.tracked_files(root, list(_DATA_DIRS) + [SITE_ENV, "DESCRIPTION"])
    except gitinfo.GitError as e:
        facts.errors["tracked"] = _redact(str(e), root)
    try:
        facts.history = gitinfo.files_in_history(root, list(_DATA_DIRS))
    except gitinfo.GitError as e:
        facts.errors["history"] = _redact(str(e), root)
    for folder, probe, _ in _DATA_PROBES:
        try:
            match = gitinfo.ignore_match(root, _probe(root, folder, probe)[0])
        except gitinfo.GitError:
            continue  # the .gitignore files are read instead
        if match is None:
            facts.ignored[folder] = False
        elif match.from_gitignore:
            facts.ignored[folder] = match.ignores
        # Otherwise only .git/info/exclude matched, which no clone shares:
        # the project's .gitignore files are read instead.
    return facts, None


# --- size and layout ---------------------------------------------------------

def _layer_files(size: str) -> List[str]:
    """The files a size adds to the one below it."""
    i = size_index(size)
    below = set(required_files(SIZES[i - 1])) if i else set()
    return [f for f in required_files(size) if f not in below]


def _names_in(folder: Path, pattern: str) -> List[str]:
    try:
        return [f.name for f in folder.iterdir()
                if f.is_file() and re.fullmatch(pattern, f.name)]
    except OSError:
        return []


def _data_raw_scripts(root: Path, synthetic: bool) -> bool:
    return any(bool(_SYNTHETIC.search(name)) == synthetic
               for name in _names_in(root / "data-raw", r".+\.[Rr]"))


# Required files whose role matters, not the template's file name: an adopted
# project may call its README README.MD or its data script build_data.R.
_ROLES = {
    "README.md": ("README (what the project is, where the data comes from, how to run it)",
                  lambda root: bool(_names_in(
                      root, r"(?i)readme(\.(md|markdown|rmd|qmd|txt))?"))),
    "LICENSE": ("licence file (LICENSE or LICENSE.md)",
                lambda root: bool(_names_in(root, r"(?i)licen[cs]e(\.(md|txt))?"))),
    "data-raw/make_data.R": ("R script in data-raw/ that builds the analysis-ready data "
                             "in data/",
                             lambda root: _data_raw_scripts(root, synthetic=False)),
    "data-raw/make_synthetic.R": ("seeded R script in data-raw/ that makes a synthetic "
                                  "dataset, so CI and new users can run the code without "
                                  "the real data",
                                  lambda root: _data_raw_scripts(root, synthetic=True)),
}


def _check_size(p: _Project) -> List[Finding]:
    out = []
    adopt = "compendium.py adopt PATH --size %s" % p.size
    if p.desc_state == "unreadable":
        out.append(_finding(
            "SIZE_MISSING_FILES", "DESCRIPTION could not be read (%s), so its declared size "
            "and its package lists were not checked; the audit inferred %s from the files "
            "present." % (p.desc_reason, p.size),
            "Save DESCRIPTION as UTF-8 text (and declare Encoding: UTF-8), or make it "
            "readable, then audit again.", "DESCRIPTION"))
    elif p.size_source == "inferred":
        if p.dcf is None:
            why = "There is no DESCRIPTION, so no size is declared"
        elif p.declared is None:
            why = "DESCRIPTION declares no %s" % SIZE_FIELD
        else:
            why = "DESCRIPTION declares the unknown size %r" % p.declared
        out.append(_finding(
            "SIZE_UNDECLARED",
            "%s; the audit inferred %s from the files present (_targets.R: large, "
            "R/*.R: medium, otherwise small)." % (why, p.size),
            "Confirm the size with the project's owner, then record it: %s." % adopt,
            "DESCRIPTION"))
    for rel in required_files(p.size):
        if rel in _OWN_CHECK:
            continue
        role = _ROLES.get(rel)
        if role is None and not p.has(rel):
            out.append(_finding(
                "SIZE_MISSING_FILES", "%s is missing; every %s compendium has it."
                % (rel, p.size),
                "Add %s (the skill's templates show what it holds), or record the size "
                "the project really is with compendium.py adopt." % rel, rel))
        elif role is not None and not role[1](p.root):
            out.append(_finding(
                "SIZE_MISSING_FILES", "There is no %s; every %s compendium has one."
                % (role[0], p.size),
                "Add one (the skill's template is %s)." % rel, rel))
    for larger in SIZES[size_index(p.size) + 1:]:
        for rel in _layer_files(larger):
            if p.has(rel):
                out.append(_finding(
                    "SIZE_EXTRA", "%s belongs to a %s compendium, but this one is %s."
                    % (rel, larger, p.size),
                    "Grow the compendium (compendium.py grow PATH --to %s), or move %s "
                    "out of the project." % (larger, rel), rel))
    if (p.root / "hpc").is_dir() and size_index(p.size) < size_index("large"):
        out.append(_finding(
            "HPC_WITHOUT_LARGE", "hpc/ is there, but the compendium is %s: the hpc add-on "
            "runs the targets pipeline in the container image, which only a large "
            "compendium has." % p.size,
            "Grow the compendium to large (compendium.py grow PATH --to large), or remove "
            "hpc/.", "hpc/"))
    return out


# --- data --------------------------------------------------------------------

def _is_data(rel: str) -> bool:
    """A path git must not track: anything under data/; under data-raw/
    anything but R scripts (.R or .r), README.md and MANIFEST* files. Files
    that only keep a folder in git (.gitkeep, .keep, .gitignore) are not
    data. data or data-raw itself is: tracked, it is a symbolic link."""
    if rel in _DATA_DIRS:
        return True
    folder, _, rest = rel.partition("/")
    if folder not in _DATA_DIRS or not rest:
        return False
    name = rest.rsplit("/", 1)[-1]
    if name in _KEEP_FILES:
        return False
    if folder == "data":
        return True
    return not (name.endswith((".R", ".r")) or name == "README.md"
                or name.startswith("MANIFEST"))


def _tracked_data_finding(rel: str) -> Finding:
    if rel in _DATA_DIRS:
        return _finding(
            "DATA_TRACKED", "%s, a symbolic link to where the data lives, is tracked by git: "
            "the path it holds belongs to one machine and can name private storage." % rel,
            "Untrack it with git rm --cached -- %s, add /%s (no trailing slash) to "
            ".gitignore, and commit." % (rel, rel), rel)
    return _finding(
        "DATA_TRACKED", "%s is tracked by git, but data never is (raw or derived): it "
        "can be large, licensed or sensitive." % rel,
        "Untrack it with git rm --cached -- %s (the file stays on disk), check that "
        ".gitignore covers it, and commit. Earlier commits still hold it: see "
        "DATA_IN_HISTORY in %s." % (shlex.quote(rel), GUIDE), rel)


_GIT_FIX = ("Fix what git reports (a repository owned by another user needs "
            "git config --global --add safe.directory and its path), then audit again.")


def _check_tracked_data(p: _Project) -> List[Finding]:
    if p.git is None:
        return []
    if "repo" in p.git.errors:
        return [_finding(
            "DATA_TRACKED", "%s, so tracked files, history and hpc/site.env were not checked."
            % p.git.errors["repo"], _GIT_FIX)]
    if p.git.tracked is None:
        return [_finding(
            "DATA_TRACKED", "%s, so tracked data, hpc/site.env and data-raw scripts were not "
            "checked." % p.git.errors["tracked"], _GIT_FIX)]
    return _capped(
        [f for f in p.git.tracked if _is_data(f)],
        _tracked_data_finding,
        lambda n: _finding(
            "DATA_TRACKED", "... and %d more data files are tracked by git." % n,
            "List them with git ls-files data data-raw, and untrack them the same way."))


def _check_data_history(p: _Project) -> List[Finding]:
    if p.git is None or "repo" in p.git.errors:
        return []
    if p.git.history is None:
        return [_finding(
            "DATA_IN_HISTORY", "%s, so the history was not checked for data."
            % p.git.errors["history"], _GIT_FIX)]
    tracked = set(p.git.tracked or ())
    # Tracked files are reported by DATA_TRACKED, whose fix points here.
    past = [f for f in p.git.history if _is_data(f) and f not in tracked]
    return _capped(
        past,
        lambda rel: _finding(
            "DATA_IN_HISTORY", "%s is not tracked now, but a commit (on some branch) still "
            "holds it, and anyone with a clone of the repository has the file." % rel,
            "Before the repository is shared, remove the file from the whole history "
            "(git filter-repo --invert-paths --path %s); if it was pushed already, treat "
            "the data as disclosed. See %s." % (shlex.quote(rel), GUIDE), rel),
        lambda n: _finding(
            "DATA_IN_HISTORY", "... and %d more data files are in the git history." % n,
            "List them with git log --all --name-only --format= -- data data-raw."))


def _untracked_script_finding(rel: str) -> Finding:
    if rel.endswith(".r"):
        fix = ("Rename it to %s.R and commit it: the template's .gitignore re-includes only "
               "*.R under data-raw/. To keep the name, add !/data-raw/*.r after /data-raw/* "
               "and commit it." % rel[:-2])
    else:
        fix = ("Commit it (git add -- %s). If .gitignore ignores it, keep /data-raw/* and add "
               "!/data-raw/*.R after it, so the scripts are tracked and the raw data is not."
               % shlex.quote(rel))
    return _finding(
        "DATA_RAW_SCRIPT_UNTRACKED", "%s is not tracked by git, but the scripts that build "
        "data/ are the only record of how it was made." % rel, fix, rel)


def _check_data_raw_tracked(p: _Project) -> List[Finding]:
    # Before DESCRIPTION is tracked the project has no commit worth the name
    # (a fresh scaffold), and untracked scripts are expected.
    if p.git is None or p.git.tracked is None or "DESCRIPTION" not in p.git.tracked:
        return []
    tracked = set(p.git.tracked)
    untracked = ["data-raw/" + name for name in sorted(_names_in(p.root / "data-raw",
                                                                  r".+\.[Rr]"))
                 if "data-raw/" + name not in tracked]
    return _capped(
        untracked, _untracked_script_finding,
        lambda n: _finding(
            "DATA_RAW_SCRIPT_UNTRACKED", "... and %d more data-raw scripts are not tracked." % n,
            "List them with git status --ignored data-raw, and commit them."))


def _glob_regex(pattern: str) -> str:
    """A gitignore glob as a regular expression, with git's meaning: * and ?
    stay within one folder, **/ at the start or between slashes is zero or
    more folders, /** at the end is everything inside."""
    out: List[str] = []
    i, n = 0, len(pattern)
    while i < n:
        if pattern.startswith("**/", i) and (i == 0 or pattern[i - 1] == "/"):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("/**", i) and i + 3 == n:
            out.append("/.*")
            i += 3
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        elif pattern[i] == "[" and pattern.find("]", i + 2) > 0:
            j = pattern.find("]", i + 2)
            body = pattern[i + 1:j]
            if body[0] in "!^":
                body = "^" + body[1:]
            out.append("[%s]" % body.replace("\\", "\\\\"))
            i = j + 1
        elif pattern[i] == "\\" and i + 1 < n:
            out.append(re.escape(pattern[i + 1]))
            i += 2
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return "".join(out)


def _rule_verdict(rule: str, rel: str, is_dir: bool) -> Optional[bool]:
    """True (ignored) or False (re-included) when a .gitignore line matches
    ``rel``, None when it does not."""
    rule = rule.rstrip()
    if not rule or rule.startswith("#"):
        return None
    negated = rule.startswith("!")
    rule = rule[1:] if negated else rule
    if rule.endswith("/"):
        if not is_dir:
            return None
        rule = rule.rstrip("/")
    try:
        if "/" in rule:  # anchored to the .gitignore's folder
            hit = re.fullmatch(_glob_regex(rule.lstrip("/")), rel) is not None
        else:  # a name, at any depth
            hit = re.fullmatch(_glob_regex(rule), rel.rsplit("/", 1)[-1]) is not None
    except re.error:  # git ignores a pattern it cannot parse
        return None
    return (not negated) if hit else None


def _gitignore_ignores(root: Path, rel: str) -> bool:
    """Whether the .gitignore files of the root and of the folders on the
    way to ``rel`` ignore it (``rel`` itself is taken as a file). Git's
    rules, except that a .gitignore in a deeper folder only adds lines: the
    last matching line wins, and a file in an ignored folder cannot be
    re-included."""
    parts = rel.split("/")
    rules: List[Tuple[str, str]] = []
    for depth in range(len(parts)):
        base = "/".join(parts[:depth])
        text = _read(root / base / ".gitignore")
        if text:
            rules += [(base, line) for line in text.splitlines()]
    for i in range(1, len(parts) + 1):
        sub, is_dir = "/".join(parts[:i]), i < len(parts)
        verdict = None
        for base, rule in rules:
            if base and not sub.startswith(base + "/"):
                continue
            v = _rule_verdict(rule, sub[len(base) + 1:] if base else sub, is_dir)
            if v is not None:
                verdict = v
        if verdict and is_dir:
            return True
        if not is_dir:
            return bool(verdict)
    return False


def _check_gitignore(p: _Project) -> List[Finding]:
    """The project's own .gitignore files must ignore the data folders: what
    .git/info/exclude or a global excludes file says protects no clone."""
    out = []
    for folder, probe, rules in _DATA_PROBES:
        rel, link = _probe(p.root, folder, probe)
        if p.git is not None and folder in p.git.ignored:
            ignored = p.git.ignored[folder]
        else:
            ignored = _gitignore_ignores(p.root, rel)
        if ignored:
            continue
        if link:
            out.append(_finding(
                "GITIGNORE_DATA", "%s is a symbolic link, and no rule of the project ignores "
                "it: a rule ending in / (such as /%s/) matches only a folder, never a link, "
                "so git add would track the link and the path it holds." % (folder, folder),
                "Add /%s (without the trailing slash) to .gitignore; it covers the folder "
                "and the link." % folder, ".gitignore"))
        else:
            out.append(_finding(
                "GITIGNORE_DATA", "The project's .gitignore does not cover %s/: a data file "
                "such as %s would be tracked by the next git add." % (folder, probe),
                "Add to .gitignore: %s (the compendium template's .gitignore has the full "
                "set)." % rules, ".gitignore"))
    return out


def _check_site_env(p: _Project) -> List[Finding]:
    if p.git is None or p.git.tracked is None or SITE_ENV not in p.git.tracked:
        return []
    return [_finding(
        "SITE_ENV_TRACKED", "hpc/site.env is tracked by git; it holds the site's account and "
        "login host, which belong to one user (hpc/site.env.example is the shared copy).",
        "Run git rm --cached hpc/site.env, make sure .gitignore has /hpc/site.env, and "
        "commit. Earlier commits still hold its values.", SITE_ENV)]


# --- environment -------------------------------------------------------------

def _check_default_nix(p: _Project) -> List[Finding]:
    """One finding per root cause (ruling R34): a missing default.nix is
    always the error ENV_NO_DEFAULT_NIX (it names flake.nix when there is
    one); a default.nix that only wraps a flake gets ENV_FLAKE_ONLY, one that
    returns a single shell ENV_SINGLE_SHELL (both migration warnings); any
    other break of the contract, an unreadable file included, is
    ENV_DEFAULT_SHAPE."""
    try:
        text = _read_checked(p.root / "default.nix")
    except _Unreadable as e:
        return [_finding(
            "ENV_DEFAULT_SHAPE", "default.nix could not be read (%s), so its shape and its "
            "package list were not checked." % e,
            "Make default.nix readable, then audit again.", "default.nix")]
    flake = p.has("flake.nix")
    flake_fix = ("Move the pin and the package list into a default.nix of the compendium "
                 "shape (%s); flake.nix may then import it. See %s." % (_SHAPE, GUIDE))
    if text is None:
        return [_finding(
            "ENV_NO_DEFAULT_NIX", "default.nix is missing: it pins nixpkgs and lists the R "
            "packages (rpkgs) every user, CI run and image gets.%s" % (
                " flake.nix does not replace it: shell.nix, container.nix and the compendium "
                "tools read default.nix." if flake else ""),
            flake_fix if flake else
            "Write default.nix as %s (the skill's template); see %s." % (_SHAPE, GUIDE),
            "default.nix")]
    if flake and _FLAKE_WRAPPER.search(_strip_noise(text, keep_strings=True)):
        return [_finding(
            "ENV_FLAKE_ONLY", "default.nix only wraps flake.nix, so the environment is defined "
            "in the flake; shell.nix, container.nix and the compendium tools need a "
            "default.nix of the compendium shape.", flake_fix, "flake.nix")]
    shape = env_shape(text)
    if shape.single_shell:
        return [_finding(
            "ENV_SINGLE_SHELL", "default.nix returns a single shell (as rix generates), so "
            "container.nix and other tools cannot reuse its package list.",
            "Make default.nix %s instead of the shell, and select .shell in shell.nix; see %s."
            % (_SHAPE, GUIDE), "default.nix")]
    problems = []
    if not shape.is_function:
        problems.append("it is not a function")
    elif "system" not in shape.args:
        problems.append("it is a function without a system argument")
    missing = [name for name in _DEFAULT_EXPORTS if name not in shape.exports]
    if missing:
        problems.append("it does not export %s" % ", ".join(missing))
    if not problems:
        return []
    return [_finding(
        "ENV_DEFAULT_SHAPE", "default.nix does not have the compendium shape: %s. shell.nix "
        "(selects .shell), container.nix (passes system, uses pkgs, rpkgs and "
        "system_packages) and the compendium tools (grow, add) rely on it."
        % "; ".join(problems),
        "Make default.nix %s, as the skill's template default.nix does; see %s."
        % (_SHAPE, GUIDE), "default.nix")]


def _check_shell_nix(p: _Project) -> List[Finding]:
    shell = p.read("shell.nix")
    if shell is None:
        return [_finding(
            "ENV_NO_SHELL_NIX", "shell.nix is missing, so nix-shell and direnv (use nix) do "
            "not enter the project's environment.",
            "Create shell.nix containing: (import ./default.nix { }).shell", "shell.nix")]
    code = _strip_noise(shell)
    # ./. imports the folder's default.nix too.
    if re.search(r"\./default\.nix\b|(?<![\w./])\./\.(?![\w./-])", code) \
            and re.search(r"\.shell\b", code):
        return []
    return [_finding(
        "ENV_SHELL_NIX_SELECT", "shell.nix does not select the shell attribute of default.nix.",
        "Make shell.nix exactly: (import ./default.nix { }).shell", "shell.nix")]


def _check_renv(p: _Project) -> List[Finding]:
    traces = [rel for rel in ("renv.lock", "renv/") if p.has(rel)]
    if "renv/activate.R" in (p.read(".Rprofile") or ""):
        traces.append(".Rprofile")
    if not traces:
        return []
    return [_finding(
        "ENV_RENV", "renv is set up here (%s), but a compendium gets its packages only from "
        "default.nix: renv would install a second set that nothing pins." % ", ".join(traces),
        "Move the packages into DESCRIPTION and rpkgs in default.nix, then delete renv.lock "
        "and renv/ and the renv line in .Rprofile; see %s." % GUIDE, traces[0])]


# --- packages ----------------------------------------------------------------

def _description_packages(dcf: Dict[str, str]) -> List[str]:
    names: List[str] = []
    for fld in ("Depends", "Imports", "Suggests"):
        for name in parse_pkg_list(dcf.get(fld, "")):
            if name not in names:
                names.append(name)
    return names


def _binding(code: str, name: str) -> Optional[str]:
    """The expression bound to ``name`` (``name = ... ;``) in Nix code
    without comments or strings, or None."""
    m = re.search(r"(?<![\w'.-])%s\s*=(?!=)" % re.escape(name), code)
    if m is None:
        return None
    depth = 0
    for i in range(m.end(), len(code)):
        c = code[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth < 0:
                return code[m.end():i]
        elif c == ";" and depth == 0 and _NEXT_BINDING.match(code, i + 1):
            return code[m.end():i]  # not the `;` of a `with x;` inside it
    return code[m.end():]


def _rpkgs_names(text: str) -> List[str]:
    """rpkgs of a default.nix as nixpkgs names: between the markers; without
    them, what the ``rpkgs = ...;`` binding lists, so the inputs of a package
    built in default.nix do not count as the project's; without such a
    binding, every ``inherit (... rPackages)`` block."""
    everything = read_rpkgs(text)
    if everything.marked:
        return everything.names
    body = _binding(_strip_noise(text), "rpkgs")
    if body is None:
        return everything.names
    names = read_rpkgs(body).names
    for rx in (_BARE_INHERIT, _WITH_RPACKAGES):
        for m in rx.finditer(body):
            names += [n for n in m.group(1).split() if _NIX_NAME.match(n) and n not in names]
    return names or everything.names


def _check_packages(p: _Project) -> List[Finding]:
    nix_text = p.read("default.nix")
    # Unreadable files are reported by their own checks; nothing here rests
    # on a guess about their contents.
    if p.desc_state != "ok" or p.dcf is None or nix_text is None:
        return []
    rpkgs = _rpkgs_names(nix_text)
    desc = _description_packages(p.dcf)
    out = []
    for name in desc:
        if name not in R_BASE_PACKAGES and r_to_nix(name) not in rpkgs:
            out.append(_finding(
                "PKG_MISSING_IN_NIX", "DESCRIPTION lists %s, but rpkgs in default.nix does not "
                "list %s: the environment has it only if another package happens to pull it "
                "in." % (name, r_to_nix(name)),
                "Add %s to rpkgs in default.nix (between the compendium:rpkgs markers), then "
                "re-enter the shell. A package that nixpkgs lacks, or one patched here, goes "
                "into the package set through rPackages.override, so rpkgs can list it."
                % r_to_nix(name), "default.nix"))
    known = {r_to_nix(n) for n in desc} | {r_to_nix(n) for n in DEV_ONLY}
    for nix_name in rpkgs:
        if nix_name not in known:
            out.append(_finding(
                "PKG_MISSING_IN_DESCRIPTION", "rpkgs in default.nix has %s, which DESCRIPTION "
                "does not list." % nix_name,
                "If the code uses it, add the R package to Imports (used in R/) or Suggests "
                "(notebooks, tests, pipeline); a developer tool goes in devOnly in "
                "default.nix; otherwise remove it from rpkgs.", "DESCRIPTION"))
    return out


def _r_code(text: str, strings: bool = True) -> str:
    """R source without comments; with ``strings=False`` the contents of
    string literals are dropped too. Newlines are kept, so line numbers hold."""
    out: List[str] = []
    quote = None
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if quote:
            if c == "\\" and i + 1 < n:
                if strings:
                    out.append(text[i:i + 2])
                elif text[i + 1] == "\n":
                    out.append("\n")
                i += 2
                continue
            if c == quote:
                quote = None
                out.append(c)
            elif strings or c == "\n":
                out.append(c)
            i += 1
        elif c in "\"'`":
            quote = c
            out.append(c)
            i += 1
        elif c == "#":
            j = text.find("\n", i)
            i = n if j < 0 else j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _chunks(text: str) -> str:
    """The R code chunks of a Quarto or R Markdown file; every other line is
    blanked, so line numbers hold."""
    out: List[str] = []
    fence = None
    for line in text.split("\n"):
        if fence is None:
            m = _CHUNK_START.match(line)
            fence = m.group(1) if m else None
            out.append("")
        elif line.strip().startswith(fence) and not line.strip().strip("`"):
            fence = None
            out.append("")
        else:
            out.append(line)
    return "\n".join(out)


def _r_source(path: Path) -> str:
    text = _read(path) or ""
    return text if path.suffix in (".R", ".r") else _chunks(text)


def _code_files(root: Path) -> Iterator[Path]:
    if (root / "_targets.R").is_file():
        yield root / "_targets.R"
    for d in _CODE_DIRS:
        for dirpath, dirnames, filenames in os.walk(root / d):
            dirnames[:] = sorted(x for x in dirnames if not x.startswith("."))
            for name in sorted(filenames):
                if name.endswith(_CODE_SUFFIXES):
                    yield Path(dirpath) / name


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _check_install_calls(p: _Project) -> List[Finding]:
    out = []
    for path in _code_files(p.root):
        code = _r_code(_r_source(path), strings=False)
        hits = list(_INSTALL_CALL.finditer(code))
        if not hits:
            continue
        rel = path.relative_to(p.root).as_posix()
        more = " (and %d more)" % (len(hits) - 1) if len(hits) > 1 else ""
        out.append(_finding(
            "PKG_INSTALL_CALLS", "%s line %d installs packages from R (%s)%s; in a compendium "
            "packages come only from default.nix." % (
                rel, _line_of(code, hits[0].start()), hits[0].group(0).rstrip("( "), more),
            "Remove the call; add the package to DESCRIPTION and rpkgs in default.nix, then "
            "re-enter the shell.", rel))
    return out


# --- container ---------------------------------------------------------------

def _check_container(p: _Project) -> List[Finding]:
    text = p.read("container.nix")
    if text is None:
        if p.size != "large":
            return []
        return [_finding(
            "CONTAINER_MISSING", "container.nix is missing; a large compendium builds its "
            "image from the same default.nix as the shell.",
            "Add container.nix from the skill's large template (it imports ./default.nix and "
            "lists no packages of its own).", "container.nix")]
    code = _strip_noise(text, keep_strings=True)
    out = []
    if not re.search(r"\./default\.nix\b", code):
        out.append(_finding(
            "CONTAINER_OWN_PKGS", "container.nix does not import ./default.nix, so the "
            "image's software can drift from the shell's.",
            "Build the image from env = import ./default.nix { inherit system; } and "
            "env.rpkgs, as the skill's container.nix does.", "container.nix"))
    elif re.search(r"\brPackages\b", code):
        out.append(_finding(
            "CONTAINER_OWN_PKGS", "container.nix names R packages itself (rPackages) instead "
            "of taking rpkgs from default.nix.",
            "List packages only in default.nix and use env.rpkgs in container.nix.",
            "container.nix"))
    refs = sorted({m.group(0) for m in _CONTAINER_DATA_REF.finditer(code)})
    if refs:
        out.append(_finding(
            "CONTAINER_DATA", "container.nix puts %s into the image; data never goes into an "
            "image, which may be shared or archived." % ", ".join(refs),
            "Remove it: the project folder is mounted at /work when the container runs "
            "(docker -v \"$PWD:/work\", Apptainer --bind).", "container.nix"))
    return out


# --- targets store -----------------------------------------------------------

def _store_setting(text: str) -> Optional[str]:
    """The store of the main project in a _targets.yaml, or None."""
    in_main = False
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0] not in " \t":
            in_main = line.split("#", 1)[0].strip() == "main:"
            continue
        m = re.match(r"\s+store\s*:\s*(.*)$", line)
        if in_main and m:
            value = re.sub(r"\s+#.*$", "", m.group(1)).strip()
            return value.strip("\"'") or None
    return None


def _store_of(p: _Project, rel_dir: str) -> str:
    """Absolute, normalised store path that a _targets.yaml in ``rel_dir``
    gives (targets' default, _targets, when it sets none)."""
    text = p.read(os.path.join(rel_dir, "_targets.yaml")) or ""
    store = _store_setting(text) or "_targets"
    return os.path.normpath(os.path.join(str(p.root), rel_dir, store))


def _check_store_yaml(p: _Project) -> List[Finding]:
    out = []
    if p.size == "large":
        for rel in ("_targets.yaml", "analysis/_targets.yaml"):
            if not p.has(rel):
                out.append(_finding(
                    "STORE_YAML_MISSING", "%s is missing: the pipeline and the notebooks "
                    "must agree where the targets store is." % rel,
                    "Add %s from the skill's large template (store: %s)." % (
                        rel, "_targets" if rel == "_targets.yaml" else "../_targets"), rel))
    if p.size != "large" and not p.has("_targets.yaml"):
        return out
    store = _store_of(p, ".")
    for sub in ("analysis", "manuscript"):
        rel = sub + "/_targets.yaml"
        if p.has(rel) and _store_of(p, sub) != store:
            want = os.path.relpath(store, str(p.root / sub))
            out.append(_finding(
                "STORE_YAML_MISMATCH", "%s points tar_read() at another store than the "
                "pipeline's (_targets.yaml)." % rel,
                "Set main: store: %s in %s." % (want, rel), rel))
    return out


def _call_args(code: str, open_paren: int) -> str:
    """The arguments of the call whose ( is at ``open_paren``, at their own
    level: what nested brackets hold is dropped."""
    out: List[str] = []
    depth = 0
    for c in code[open_paren:]:
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                break
        elif depth == 1:
            out.append(c)
    return "".join(out)


def _store_hits(source: str) -> List[Tuple[int, str]]:
    """(line, what) for every place R code picks a targets store itself: a
    targets call given store =, any tar_config_set(), and a string that is a
    path into _targets. store = elsewhere (dplyr::mutate(store = ...)) is
    someone else's argument."""
    hits: List[Tuple[int, str]] = []
    bare = _r_code(source, strings=False)  # store = inside a string is not code
    for m in _TAR_CALL.finditer(bare):
        if m.group(1) == "tar_config_set":
            hits.append((_line_of(bare, m.start()), "tar_config_set()"))
        elif _STORE_ARG.search(_call_args(bare, m.end() - 1)):
            hits.append((_line_of(bare, m.start()), "%s(store = )" % m.group(1)))
    code = _r_code(source)
    for m in _STRING.finditer(code):
        if _STORE_LITERAL.search(m.group(1) or m.group(2) or ""):
            hits.append((_line_of(code, m.start()), m.group(0)))
            break
    return hits


def _check_notebook_store(p: _Project) -> List[Finding]:
    out = []
    for path in sorted((p.root / "analysis").glob("*.qmd")):
        hits = _store_hits(_r_source(path))
        if not hits:
            continue
        line, what = min(hits)
        rel = path.relative_to(p.root).as_posix()
        out.append(_finding(
            "NOTEBOOK_STORE_PATH", "%s line %d sets the targets store path itself (%s)."
            % (rel, line, what),
            "Remove the path: analysis/_targets.yaml points targets at the project's store, "
            "so notebooks call targets::tar_read(name) and nothing else.", rel))
    return out


_CHECKS = (
    _check_size,
    _check_tracked_data,
    _check_data_history,
    _check_data_raw_tracked,
    _check_gitignore,
    _check_site_env,
    _check_default_nix,
    _check_shell_nix,
    _check_renv,
    _check_packages,
    _check_install_calls,
    _check_container,
    _check_store_yaml,
    _check_notebook_store,
)


def _read_description(root: Path) -> Tuple[str, Optional[Dict[str, str]], str]:
    """(state, fields, reason): state is "ok", "missing" or "unreadable"."""
    path = root / "DESCRIPTION"
    if not path.is_file():
        return "missing", None, ""
    try:
        # UTF-8, or latin-1 when its Encoding field says so (as R reads it).
        return "ok", parse_dcf(decode_description(path.read_bytes())), ""
    except UnicodeDecodeError:
        return "unreadable", None, "it is not UTF-8 text, and it declares no latin1 Encoding"
    except OSError as e:
        return "unreadable", None, e.strerror or type(e).__name__
    except ValueError as e:
        return "unreadable", None, str(e)


def audit(path: Path) -> AuditReport:
    """Run every check on the project at ``path`` (read-only)."""
    root = Path(path)
    if not root.is_dir():
        raise ValueError("%s is not a directory" % root)
    desc_state, dcf, desc_reason = _read_description(root)
    declared = dcf.get(SIZE_FIELD) if dcf is not None else None
    if declared in SIZES:
        size, source = declared, "declared"
    else:
        size, source = infer_size(root), "inferred"
    git, note = _git_facts(root)
    project = _Project(root, size, source, declared, dcf, git, desc_state, desc_reason)
    findings = [note] if note else []
    for check in _CHECKS:
        findings += check(project)
    return AuditReport(size=size, size_source=source, findings=findings)
