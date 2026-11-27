"""``grow``: move a compendium up a size without overwriting anything."""
from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List

from . import description
from .nixenv import NoMarkers, add_rpkgs, r_to_nix
from .render import apply_plan, plan_layer
from .scaffold import ROXYGEN_FIELD, TEMPLATES_DIR, MissingLayer, image_name
from .sizes import SIZES, layers_for, packages_for, size_index

ROXYGEN = ROXYGEN_FIELD.split(": ", 1)[1]

# What the tool cannot do for the user, by target size. Growing over two sizes
# lists the steps of each in turn.
MANUAL_STEPS: Dict[str, List[str]] = {
    "medium": [
        "Move code that several notebooks repeat into documented functions in R/, "
        "then run roxygen2::roxygenise() in the shell to update man/ and NAMESPACE.",
        "Add tests for those functions in tests/testthat/.",
        "In notebooks, load the functions with pkgload::load_all(here::here()).",
        "Update the Layout section of README.md (R/, man/, NAMESPACE, tests/).",
        "Leave the shell and re-enter it (nix-shell), so the new packages are available.",
    ],
    "large": [
        "Move the steps that are expensive or shared by several notebooks into functions "
        "in R/ and targets in _targets.R. The pipeline starts from data_file "
        "(data/dataset.rds) and never reads data-raw/.",
        "In the notebooks, replace those computations with targets::tar_read(<target>).",
        "Leave the shell and re-enter it (nix-shell) so targets and crew are available, "
        "then run targets::tar_make() and check the steps with targets::tar_manifest(). "
        "For the graph, targets::tar_visnetwork() needs visNetwork: add it to devOnly in "
        "default.nix.",
        "Build the container image with nix-build container.nix -o result-image (on macOS "
        "this needs a Linux builder; see references/container-and-hpc.md).",
        "Update the Layout and Running sections of README.md (_targets.R, container.nix, "
        "run targets::tar_make() before rendering the notebooks).",
    ],
}


@dataclass
class GrowResult:
    added: List[Path] = field(default_factory=list)
    skipped: List[Path] = field(default_factory=list)
    packages_added: List[str] = field(default_factory=list)
    nix_edited: bool = False
    manual_steps: List[str] = field(default_factory=list)


# `grow` renders templates with only the keys below, so a layer template may
# use no other placeholder.
def values_from_project(path: Path) -> Dict[str, str]:
    """Render values taken from an existing project: package and title from
    DESCRIPTION, the current year, the size recorded there, and the image name
    derived from the package name."""
    dcf = description.read_dcf(Path(path) / "DESCRIPTION")
    package = dcf.get("Package", "")
    return {
        "package": package,
        "title": dcf.get("Title", ""),
        "year": str(datetime.date.today().year),
        "size": dcf.get(description.SIZE_FIELD, ""),
        "image_name": image_name(package),
    }


def grow(path: Path, to: str) -> GrowResult:
    root = Path(path)
    desc = root / "DESCRIPTION"
    if not desc.is_file():
        raise ValueError("%s has no DESCRIPTION; is this a compendium? Use `adopt` to set "
                         "up an existing project." % root)
    current = description.get_size(desc)
    if current is None:
        raise ValueError("DESCRIPTION declares no %s; run `adopt` first to record the size "
                         "of this project." % description.SIZE_FIELD)
    if current not in SIZES:
        raise ValueError("DESCRIPTION declares unknown size %r (expected one of %s)"
                         % (current, ", ".join(SIZES)))
    if size_index(to) <= size_index(current):
        raise ValueError("the compendium is already %r; `grow` only moves to a larger size "
                         "than %r" % (current, current))
    layers = layers_for(to)[size_index(current) + 1:]
    for layer in layers:  # check before writing anything
        if not (TEMPLATES_DIR / layer).is_dir():
            raise MissingLayer("size %r needs the %r templates, which are not in %s; this "
                               "version of the skill cannot grow to it" % (to, layer, TEMPLATES_DIR))
    values = values_from_project(root)
    values["size"] = to
    result = GrowResult()
    new_pkgs: List[str] = []
    prev = current
    for layer in layers:
        written, skipped = apply_plan(plan_layer(TEMPLATES_DIR / layer, root, values),
                                      skip_existing=True)
        result.added += written
        result.skipped += skipped
        have = set(packages_for(prev).suggests)
        new_pkgs += [p for p in packages_for(layer).suggests if p not in have]
        prev = layer
        result.manual_steps += MANUAL_STEPS.get(layer, [])
    result.packages_added = description.add_packages(desc, "Suggests", new_pkgs)
    fields = description.read_dcf(desc)
    if size_index(to) >= size_index("medium") and "Roxygen" not in fields:
        description.set_field(desc, "Roxygen", ROXYGEN)
    nix = root / "default.nix"
    names = [r_to_nix(p) for p in new_pkgs]
    try:
        text = nix.read_text()
        updated = add_rpkgs(text, names)
        if updated != text:
            nix.write_text(updated)
            result.nix_edited = True
    except (NoMarkers, FileNotFoundError):
        result.manual_steps.insert(
            0, "Add these names to rpkgs in default.nix: %s" % " ".join(names))
    description.set_size(desc, to)
    return result
