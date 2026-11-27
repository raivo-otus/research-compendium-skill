"""``audit``: check a compendium, scaffolded or adopted, against the model.

The checks follow the design's compendium model (layout by size, data rules,
environment rules). They are deterministic and strictly read-only: files
are only read, and git only through :mod:`gitinfo`. Every finding has a code
(see FINDING_CODES), a severity, a message, a fix and the path it is about,
relative to the project root. references/auditing.md explains each code.
"""
from __future__ import annotations

import fnmatch
import os
import re
import shlex
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

from . import gitinfo
from .description import SIZE_FIELD, parse_pkg_list, read_dcf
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

# Packages that come with R itself (base and recommended). nixpkgs' R
# includes them, so a DESCRIPTION may list them (real ones often name stats,
# utils or Matrix) without a matching entry in rpkgs.
R_SHIPPED_PACKAGES = frozenset({
    # base
    "base", "compiler", "datasets", "graphics", "grDevices", "grid", "methods",
    "parallel", "splines", "stats", "stats4", "tcltk", "tools", "utils",
    # recommended
    "boot", "class", "cluster", "codetools", "foreign", "KernSmooth", "lattice",
    "MASS", "Matrix", "mgcv", "nlme", "nnet", "rpart", "spatial", "survival",
})

SITE_ENV = "hpc/site.env"
_DATA_DIRS = ("data", "data-raw")
# Paths that must be ignored: one file in each data folder.
_IGNORE_PROBES = {
    "data/x.rds": ("data/", "/data/"),
    "data-raw/x.csv": ("data-raw/", "/data-raw/*, !/data-raw/*.R, !/data-raw/README.md "
                                    "and !/data-raw/MANIFEST*"),
}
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
    tracked: List[str]    # tracked: paths under data/ and data-raw/, hpc/site.env, DESCRIPTION
    history: List[str]    # paths under data/ and data-raw/ in any commit
    unignored: List[str]  # probes of _IGNORE_PROBES that git would not ignore


@dataclass
class _Project:
    root: Path
    size: str
    size_source: str
    declared: Optional[str]
    dcf: Optional[Dict[str, str]]
    git: Optional[_GitFacts]

    def read(self, rel: str) -> Optional[str]:
        return _read(self.root / rel)

    def has(self, rel: str) -> bool:
        """A file, or (``rel`` ending in ``/``) a folder, exists."""
        p = self.root / rel
        return p.is_dir() if rel.endswith("/") else p.is_file()


def _read(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None
    except OSError:
        return None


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

def _git_facts(root: Path) -> Tuple[Optional[_GitFacts], Optional[Finding]]:
    skipped = "so tracked files and history were not checked"
    try:
        if not gitinfo.is_git_repo(root):
            return None, _finding(
                "NOT_GIT", "The project is not a git repository, %s." % skipped,
                "Run git init and commit the code; .gitignore keeps the data out of git.")
        tracked = gitinfo.tracked_files(root, list(_DATA_DIRS) + [SITE_ENV, "DESCRIPTION"])
        history = gitinfo.files_in_history(root, list(_DATA_DIRS))
        unignored = [p for p in _IGNORE_PROBES if not gitinfo.is_ignored(root, p)]
    except gitinfo.GitError as e:
        # git's messages name the repository; findings use relative paths only.
        msg = str(e)
        for absolute in sorted({str(root.resolve()), str(root.absolute())}, key=len,
                               reverse=True):
            msg = msg.replace(absolute, ".")
        return None, _finding(
            "NOT_GIT", "%s, %s." % (msg, skipped),
            "Install git, or repair the repository, then audit again.")
    return _GitFacts(tracked, history, unignored), None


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
    if p.size_source == "inferred":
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
    anything but R scripts, README.md and MANIFEST* files."""
    if rel.startswith("data/"):
        return True
    if rel.startswith("data-raw/"):
        name = rel.rsplit("/", 1)[-1]
        return not (name.endswith(".R") or name == "README.md" or name.startswith("MANIFEST"))
    return False


def _check_tracked_data(p: _Project) -> List[Finding]:
    if p.git is None:
        return []
    tracked = [f for f in p.git.tracked if _is_data(f)]
    return _capped(
        tracked,
        lambda rel: _finding(
            "DATA_TRACKED", "%s is tracked by git, but data never is (raw or derived): it "
            "can be large, licensed or sensitive." % rel,
            "Untrack it with git rm --cached -- %s (the file stays on disk), check that "
            ".gitignore covers it, and commit. Earlier commits still hold it: see "
            "DATA_IN_HISTORY in %s." % (shlex.quote(rel), GUIDE), rel),
        lambda n: _finding(
            "DATA_TRACKED", "... and %d more data files are tracked by git." % n,
            "List them with git ls-files data data-raw, and untrack them the same way."))


def _check_data_history(p: _Project) -> List[Finding]:
    if p.git is None:
        return []
    tracked = set(p.git.tracked)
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


def _check_data_raw_tracked(p: _Project) -> List[Finding]:
    # Before DESCRIPTION is tracked the project has no commit worth the name
    # (a fresh scaffold), and untracked scripts are expected.
    if p.git is None or "DESCRIPTION" not in p.git.tracked:
        return []
    tracked = set(p.git.tracked)
    untracked = ["data-raw/" + name for name in sorted(_names_in(p.root / "data-raw",
                                                                  r".+\.[Rr]"))
                 if "data-raw/" + name not in tracked]
    return _capped(
        untracked,
        lambda rel: _finding(
            "DATA_RAW_SCRIPT_UNTRACKED", "%s is not tracked by git, but the scripts that build "
            "data/ are the only record of how it was made." % rel,
            "Commit it (git add -- %s). If .gitignore ignores it, keep /data-raw/* and add "
            "!/data-raw/*.R after it, so the scripts are tracked and the raw data is not."
            % shlex.quote(rel), rel),
        lambda n: _finding(
            "DATA_RAW_SCRIPT_UNTRACKED", "... and %d more data-raw scripts are not tracked." % n,
            "List them with git status --ignored data-raw, and commit them."))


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
    if "/" in rule:  # anchored to the .gitignore's folder
        rule = rule.lstrip("/")
        pats = [rule, rule[3:]] if rule.startswith("**/") else [rule]
        hit = any(fnmatch.fnmatchcase(rel, pat) for pat in pats)
    else:
        hit = fnmatch.fnmatchcase(rel.rsplit("/", 1)[-1], rule)
    return (not negated) if hit else None


def _gitignore_ignores(root: Path, rel: str) -> bool:
    """Outside git: whether the .gitignore files of the root and of the
    folders on the way to ``rel`` ignore it. A subset of git's rules, enough
    for the data rules: the last matching line wins, and a file in an ignored
    folder cannot be re-included."""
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
    if p.git is not None:
        unignored = p.git.unignored
    else:
        unignored = [rel for rel in _IGNORE_PROBES if not _gitignore_ignores(p.root, rel)]
    out = []
    for probe in unignored:
        folder, rules = _IGNORE_PROBES[probe]
        out.append(_finding(
            "GITIGNORE_DATA", "The project's ignore rules do not cover %s: a data file such as "
            "%s would be tracked by the next git add." % (folder, probe),
            "Add to .gitignore: %s (the compendium template's .gitignore has the full "
            "set)." % rules, ".gitignore"))
    return out


def _check_site_env(p: _Project) -> List[Finding]:
    if p.git is None or SITE_ENV not in p.git.tracked:
        return []
    return [_finding(
        "SITE_ENV_TRACKED", "hpc/site.env is tracked by git; it holds the site's account and "
        "login host, which belong to one user (hpc/site.env.example is the shared copy).",
        "Run git rm --cached hpc/site.env, make sure .gitignore has /hpc/site.env, and "
        "commit. Earlier commits still hold its values.", SITE_ENV)]


# --- environment -------------------------------------------------------------

def _check_default_nix(p: _Project) -> List[Finding]:
    """One finding per root cause: a recognised foreign layout (the flake
    holds the environment, or default.nix returns a single shell) gets its
    migration warning; any other break of the default.nix contract gets the
    error (missing file, or wrong shape)."""
    text = p.read("default.nix")
    flake = p.has("flake.nix")
    flake_fix = ("Move the pin and the package list into a default.nix of the compendium "
                 "shape (%s); flake.nix may then import it. See %s." % (_SHAPE, GUIDE))
    if text is None:
        if flake:
            return [_finding(
                "ENV_FLAKE_ONLY", "The environment is defined only in flake.nix; there is no "
                "default.nix, which shell.nix, container.nix and the compendium tools need.",
                flake_fix, "flake.nix")]
        return [_finding(
            "ENV_NO_DEFAULT_NIX", "default.nix is missing: it pins nixpkgs and lists the R "
            "packages (rpkgs) every user, CI run and image gets.",
            "Write default.nix as %s (the skill's template); see %s." % (_SHAPE, GUIDE),
            "default.nix")]
    if flake and _FLAKE_WRAPPER.search(_nix_code(text)):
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
    code = _nix_code(shell)
    if re.search(r"\./default\.nix\b", code) and re.search(r"\.shell\b", code):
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


def _nix_code(text: str) -> str:
    """Nix text without comments (strings kept)."""
    return "\n".join(re.sub(r"(^|\s)#.*", "", line) for line in text.splitlines())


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
    if p.dcf is None or nix_text is None:
        return []
    rpkgs = _rpkgs_names(nix_text)
    desc = _description_packages(p.dcf)
    out = []
    for name in desc:
        if name not in R_SHIPPED_PACKAGES and r_to_nix(name) not in rpkgs:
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
    code = _nix_code(text)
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


def _check_notebook_store(p: _Project) -> List[Finding]:
    out = []
    for path in sorted((p.root / "analysis").glob("*.qmd")):
        code = _r_code(_r_source(path))
        hits = [m for m in (_STORE_ARG.search(code), next(
            (m for m in _STRING.finditer(code)
             if _STORE_LITERAL.search(m.group(1) or m.group(2) or "")), None)) if m]
        if not hits:
            continue
        hit = min(hits, key=lambda m: m.start())
        rel = path.relative_to(p.root).as_posix()
        out.append(_finding(
            "NOTEBOOK_STORE_PATH", "%s line %d sets the targets store path itself (%s)."
            % (rel, _line_of(code, hit.start()), hit.group(0)),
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


def _read_description(root: Path) -> Optional[Dict[str, str]]:
    path = root / "DESCRIPTION"
    if not path.is_file():
        return None
    try:
        return read_dcf(path)
    except (OSError, ValueError):  # unreadable, or not text
        return {}


def audit(path: Path) -> AuditReport:
    """Run every check on the project at ``path`` (read-only)."""
    root = Path(path)
    if not root.is_dir():
        raise ValueError("%s is not a directory" % root)
    dcf = _read_description(root)
    declared = dcf.get(SIZE_FIELD) if dcf is not None else None
    if declared in SIZES:
        size, source = declared, "declared"
    else:
        size, source = infer_size(root), "inferred"
    git, note = _git_facts(root)
    project = _Project(root, size, source, declared, dcf, git)
    findings = [note] if note else []
    for check in _CHECKS:
        findings += check(project)
    return AuditReport(size=size, size_source=source, findings=findings)
