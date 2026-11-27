"""Scaffold a new compendium: template values and the `new` command."""
from __future__ import annotations

import datetime
import json
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

from .description import format_pkg_field
from .nixenv import format_rpkgs_block, r_to_nix
from .render import ConflictError, PlannedFile, apply_plan, merge_plans, plan_layer
from .sizes import DEMO_PACKAGES, DEMO_REMOVES, layers_for, packages_for

# <skill>/scripts/compendium_lib/scaffold.py -> <skill>/templates
TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "templates"

# R's rule for package names: letters, digits and dots, at least two
# characters, starting with a letter and not ending with a dot.
PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9.]*[A-Za-z0-9]$")

_ADDONS_LINE = (
    "Optional add-ons: CI (.github/workflows/), manuscript/ (Quarto), sharing\n"
    "metadata (CITATION.cff, .zenodo.json); large only: hpc/ (SLURM + Apptainer)."
)

_SMALL_ROWS = """\
├── DESCRIPTION      metadata; Imports = packages R/ code uses; Suggests =
│                    packages used only by tests, notebooks or the pipeline;
│                    Config/compendium/size
├── README.md        what this is, how to get the data, how to run it
├── LICENSE(.md)     code licence (data and text are licensed separately)
├── default.nix      pinned nixpkgs; R, R packages and Quarto
├── shell.nix        entry point for nix-shell (uses default.nix)
├── .envrc           optional: direnv loads the shell (`use nix`)
├── .gitignore       data is never tracked by git
├── data-raw/        raw inputs (not tracked) + scripts that build data/
├── data/            analysis-ready data (not tracked, read-only)"""

_MEDIUM_ROWS = """\
├── R/  man/  NAMESPACE  functions shared by notebooks, roxygen-documented;
│                    notebooks call pkgload::load_all()
├── tests/testthat/  tests for the functions in R/
├── .Rbuildignore    files R CMD build leaves out (data, analysis, Nix files)"""

_LARGE_ROWS = """\
├── _targets.R       pipeline for shared, heavy steps; uses functions in R/
├── _targets.yaml    targets store: _targets/ (not tracked)
├── analysis/_targets.yaml  store: ../_targets, so notebooks use tar_read()
├── container.nix    OCI image built from default.nix (software only)"""

_ANALYSIS_ROW = "└── analysis/        Quarto notebooks"


def _tree(rows: List[str], analysis_note: str) -> str:
    return "\n".join([".", *rows, _ANALYSIS_ROW + analysis_note, "", _ADDONS_LINE])


# README "Layout" section for each size (spec section 5.1).
LAYOUT_TREES: Dict[str, str] = {
    "small": _tree([_SMALL_ROWS], "; compute directly from data/"),
    "medium": _tree([_SMALL_ROWS, _MEDIUM_ROWS], "; call the functions in R/"),
    "large": _tree([_SMALL_ROWS, _MEDIUM_ROWS, _LARGE_ROWS],
                   "; read pipeline results with tar_read()"),
}


# Documentation is generated from roxygen comments in R/ (medium and up).
ROXYGEN_FIELD = "Roxygen: list(markdown = TRUE)"


class MissingLayer(ValueError):
    """The templates for a size layer are not installed."""


def load_pin(templates_dir: Optional[Path] = None) -> Dict[str, str]:
    pin = json.loads((Path(templates_dir or TEMPLATES_DIR) / "pin.json").read_text(encoding="utf-8"))
    for key in ("rev", "sha256", "branch", "date"):
        if not pin.get(key):
            raise ValueError("templates/pin.json lacks %r" % key)
    return pin


def image_name(package: str) -> str:
    """Name of the container image (large): OCI image names must be lower case."""
    return package.lower()


def _check_line(name: str, value: str) -> str:
    if not value or not value.strip() or "\n" in value or "\r" in value:
        raise ValueError("%s must be a non-empty single line, got %r" % (name, value))
    return value.strip()


def _r_string(s: str) -> str:
    return '"%s"' % s.replace("\\", "\\\\").replace('"', '\\"')


def build_values(
    *,
    package: str,
    title: str,
    author_given: str,
    author_family: str,
    author_email: Optional[str],
    size: str,
    extra_imports: Iterable[str] = (),
    extra_suggests: Iterable[str] = (),
) -> Dict[str, str]:
    """Placeholder values for every template of ``size``."""
    if not PACKAGE_RE.match(package or ""):
        raise ValueError(
            "invalid package name %r: use letters, digits and dots, at least two "
            "characters, starting with a letter and not ending with a dot" % package
        )
    title = _check_line("title", title)
    given = _check_line("author given name", author_given)
    family = _check_line("author family name", author_family)
    person = [_r_string(given), _r_string(family)]
    if author_email is not None:
        email = _check_line("author e-mail", author_email)
        if not re.match(r"^[^@\s\"\\]+@[^@\s\"\\]+\.[^@\s\"\\]+$", email):
            raise ValueError("author e-mail %r does not look like an address" % email)
        person.append("email = " + _r_string(email))
    pkgs = packages_for(size)  # also validates size
    imports = list(pkgs.imports) + list(extra_imports)
    suggests = [p for p in list(pkgs.suggests) + list(extra_suggests) if p not in imports]
    pin = load_pin()
    return {
        "package": package,
        "title": title,
        "authors_r": "person(%s, role = c(\"aut\", \"cre\"))" % ", ".join(person),
        "license_holder": "%s %s" % (given, family),
        "year": str(datetime.date.today().year),
        "size": size,
        "nixpkgs_rev": pin["rev"],
        "nixpkgs_sha256": pin["sha256"],
        "imports_field": format_pkg_field("Imports", imports),
        "suggests_field": format_pkg_field("Suggests", suggests),
        "roxygen_field": ROXYGEN_FIELD if size != "small" else "",
        "rpkgs_block": format_rpkgs_block(r_to_nix(p) for p in imports + suggests),
        "layout_tree": LAYOUT_TREES[size],
        "image_name": image_name(package),
    }


def _conflicts(plan: List[PlannedFile], root: Path) -> List[Path]:
    """Planned files that exist, plus existing files where a directory must go
    (a planned file's parent, or data/)."""
    found = {pf.dest for pf in plan if pf.dest.exists()}
    dirs = {root / "data"}
    for pf in plan:
        dirs.update(root / d for d in pf.dest.relative_to(root).parents if d != Path("."))
    found.update(d for d in dirs if d.exists() and not d.is_dir())
    return sorted(found)


def new_compendium(path: Path, *, size: str, values: Dict[str, str],
                   addons: Sequence[str] = (), profile: Optional[str] = None,
                   demo: bool = False) -> List[Path]:
    """Write every layer up to ``size``, plus the chosen add-ons, into ``path``
    and create an empty data/.

    With ``demo`` the demo layer's files replace the skeleton's placeholders;
    ``values`` must then come from build_values with the DEMO_PACKAGES of the
    size as extra packages, so DESCRIPTION and default.nix list them.

    Writes nothing and raises ConflictError when any destination exists, or
    ValueError when an add-on, the profile or an add-on's minimum size is wrong.
    Returns the created paths (files, plus data/ when it was created), sorted.
    """
    # addons imports this module, so import it here rather than at the top.
    from . import addons as addons_mod

    root = Path(path)
    if root.exists() and not root.is_dir():
        raise ValueError("%s exists and is not a directory" % root)
    if values.get("size") != size:
        raise ValueError("values were built for size %r, not %r" % (values.get("size"), size))
    chosen = addons_mod.check_addons(addons, size=size, profile=profile, hint="use --size %s")
    if demo:
        # Like the skeleton, the demo is layered: a large demo needs the
        # medium demo's functions in R/ and the small demo's data scripts.
        demo_dirs = [TEMPLATES_DIR / "demo" / layer for layer in layers_for(size)]
        for d in demo_dirs:
            if not d.is_dir():
                raise MissingLayer("size %r has no demo templates in %s" % (size, d))
        for pkg in DEMO_PACKAGES[size].imports + DEMO_PACKAGES[size].suggests:
            if pkg not in values["imports_field"] + values["suggests_field"]:
                raise ValueError("values lack the demo package %r: build them with "
                                 "build_values(extra_imports/extra_suggests)" % pkg)
    plans = []
    for layer in layers_for(size):
        layer_dir = TEMPLATES_DIR / layer
        if not layer_dir.is_dir():
            raise MissingLayer(
                "size %r needs the %r templates, which are not in %s; this version "
                "of the skill cannot scaffold it" % (size, layer, TEMPLATES_DIR)
            )
        plans.append(plan_layer(layer_dir, root, values))
    if demo:
        # Placeholders the demo has no counterpart file for are dropped from
        # the plan, never written and deleted. Demo files that share a path
        # with a skeleton file replace it in merge_plans.
        gone = {root / rel for rel in DEMO_REMOVES.get(size, ())}
        plans = [[pf for pf in plan if pf.dest not in gone] for plan in plans]
        plans += [plan_layer(d, root, values) for d in demo_dirs]
    # The same files, rendered the same way, as `add` writes later.
    plans += [addons_mod.plan_addon(root, a, values, profile=profile) for a in chosen]
    plan = merge_plans(*plans)
    conflicts = _conflicts(plan, root)
    if conflicts:
        raise ConflictError(conflicts)
    written, _ = apply_plan(plan)
    data_dir = root / "data"
    if not data_dir.is_dir():
        data_dir.mkdir(parents=True)
        written.append(data_dir)
    return sorted(written)
