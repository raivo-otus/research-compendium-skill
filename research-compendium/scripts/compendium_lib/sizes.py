"""Size model: layers, add-ons, package sets and required files."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

SIZES = ("small", "medium", "large")
ADDONS = ("ci", "manuscript", "sharing", "hpc")
ADDON_MIN_SIZE = {"hpc": "large"}
PROFILES = ("generic-slurm", "csc")
DEV_ONLY = ("languageserver", "roxygen2")


@dataclass(frozen=True)
class PackageSet:
    imports: Tuple[str, ...]
    suggests: Tuple[str, ...]


_SUGGESTS: Dict[str, Tuple[str, ...]] = {
    "small": ("here", "knitr", "rmarkdown"),
    "medium": ("pkgload", "testthat"),
    "large": ("crew", "tarchetypes", "targets"),
}

# The demo layer (worked example on synthetic community data). Not cumulative:
# only the entry for the chosen size applies. Small notebooks are not package
# code, so vegan is a Suggests there; medium and large call it from R/.
DEMO_PACKAGES: Dict[str, PackageSet] = {
    "small": PackageSet((), ("vegan",)),
    "medium": PackageSet(("vegan",), ()),
    "large": PackageSet(("vegan",), ()),
}

# Skeleton placeholders the demo replaces with files of other names. They are
# never planned, so they are not written and then deleted.
_DEMO_PLACEHOLDERS = (
    "R/object_summary.R", "man/object_summary.Rd",
    "tests/testthat/test-object_summary.R", "analysis/summary.qmd",
)
DEMO_REMOVES: Dict[str, Tuple[str, ...]] = {
    "medium": _DEMO_PLACEHOLDERS,
    "large": _DEMO_PLACEHOLDERS,
}

_FILES: Dict[str, Tuple[str, ...]] = {
    "small": (
        "DESCRIPTION", "README.md", "LICENSE", "default.nix", "shell.nix", ".gitignore",
        "data-raw/make_data.R", "data-raw/make_synthetic.R", "analysis/",
    ),
    "medium": ("NAMESPACE", "R/", "man/", "tests/testthat.R", "tests/testthat/"),
    "large": ("_targets.R", "_targets.yaml", "analysis/_targets.yaml", "container.nix"),
}


def size_index(size: str) -> int:
    try:
        return SIZES.index(size)
    except ValueError:
        raise ValueError("unknown size %r (expected one of %s)" % (size, ", ".join(SIZES)))


def layers_for(size: str) -> List[str]:
    return list(SIZES[: size_index(size) + 1])


def packages_for(size: str) -> PackageSet:
    suggests: List[str] = []
    for layer in layers_for(size):
        suggests.extend(_SUGGESTS[layer])
    return PackageSet(imports=(), suggests=tuple(suggests))


def required_files(size: str) -> List[str]:
    files: List[str] = []
    for layer in layers_for(size):
        files.extend(_FILES[layer])
    return files
