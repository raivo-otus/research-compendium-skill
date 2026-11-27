"""``add``: optional add-ons (ci, manuscript, sharing, hpc).

``new --addons`` plans the same files through :func:`plan_addon`, so a
compendium made with add-ons and one that gets them later are identical.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from . import description, scaffold
from .grow import values_from_project
from .render import PlannedFile, apply_plan, plan_layer, render_text
from .sizes import ADDON_MIN_SIZE, ADDONS, PROFILES, SIZES, size_index

# `add` can only take values from the project (grow.values_from_project), so
# add-on templates may use no other placeholder.
ADDON_KEYS = ("package", "title", "year", "size", "image_name")
DEFAULT_PROFILE = "generic-slurm"
# The site profile is rendered here; hpc/site.env (the user's copy) is never
# written, because it holds an account and a login host.
SITE_ENV_EXAMPLE = "hpc/site.env.example"

# What the tool cannot do for the user, per add-on.
MANUAL_STEPS: Dict[str, List[str]] = {
    "ci": [
        "Commit .github/workflows/check.yml and push to GitHub. On every push and pull "
        "request it builds the Nix environment and runs the analysis on the synthetic data "
        "(data-raw/make_synthetic.R); the first run downloads the whole environment and "
        "takes a while.",
    ],
    "manuscript": [
        "Write the paper in manuscript/manuscript.qmd and its references in "
        "manuscript/references.bib, and render it with "
        "nix-shell --run \"quarto render manuscript/manuscript.qmd\". Rendered files are "
        "not tracked by git.",
    ],
    "sharing": [
        "Replace every EDIT-ME value in CITATION.cff and .zenodo.json: the authors in "
        "citation order, with their ORCID iDs and affiliations (remove the orcid entry of "
        "an author without one). GitHub reads CITATION.cff and Zenodo reads .zenodo.json, "
        "so keep the two in step.",
        "At release: tag it, archive it on Zenodo (GitHub integration), then add the DOI to "
        "CITATION.cff and to the Citation section of README.md.",
    ],
    "hpc": [
        "Copy hpc/site.env.example to hpc/site.env and replace the values written "
        "<like this> (account, login host, remote directory). hpc/site.env is not tracked "
        "by git.",
        "Build the image with nix-build container.nix -o result-image and convert it where "
        "Apptainer runs with bash hpc/build_sif.sh result-image; check it with "
        "bash hpc/check_image.sh <image>.sif.",
        "Copy the code with bash hpc/sync.sh push (data files stay behind: place the data "
        "on the cluster as its access rules allow, and set SITE_DATA_DIR if it lives "
        "outside the project). On the cluster, run bash hpc/submit.sh all --dry-run, then "
        "without --dry-run.",
        "Bring the results back with bash hpc/sync.sh pull. The targets store holds every "
        "target's value, including the data the pipeline reads and everything derived "
        "from it: when data must not leave the cluster, use bash hpc/sync.sh pull "
        "--code-only and render the notebooks on the cluster. Details: hpc/README.md.",
    ],
}


@dataclass
class AddResult:
    added: List[Path] = field(default_factory=list)
    skipped: List[Path] = field(default_factory=list)
    manual_steps: List[str] = field(default_factory=list)


def check_addons(addons: Sequence[str], *, size: str, profile: Optional[str],
                 hint: str) -> List[str]:
    """Validate add-on names, the profile and minimum sizes before anything is
    written. Returns the add-ons in order, without duplicates. ``hint`` says how
    to reach the size an add-on needs (``%s`` is that size)."""
    chosen: List[str] = []
    for addon in addons:
        if addon not in ADDONS:
            raise ValueError("unknown add-on %r (expected one of %s)" % (addon, ", ".join(ADDONS)))
        if addon not in chosen:
            chosen.append(addon)
    if profile is not None:
        if profile not in PROFILES:
            raise ValueError("unknown profile %r (expected one of %s)"
                             % (profile, ", ".join(PROFILES)))
        if "hpc" not in chosen:
            raise ValueError("--profile applies only to the hpc add-on")
    for addon in chosen:
        need = ADDON_MIN_SIZE.get(addon)
        if need and (size not in SIZES or size_index(size) < size_index(need)):
            raise ValueError("%s add-on needs a %s compendium; %s" % (addon, need, hint % need))
    return chosen


def plan_addon(root: Path, addon: str, values: Dict[str, str], *,
               profile: Optional[str] = None) -> List[PlannedFile]:
    """The files of one add-on for the compendium at ``root``. Validate the
    choice with :func:`check_addons` first."""
    templates = Path(scaffold.TEMPLATES_DIR)
    addon_dir = templates / "addons" / addon
    if not addon_dir.is_dir():
        raise scaffold.MissingLayer("the %r add-on templates are not in %s"
                                    % (addon, addon_dir.parent))
    vals = {k: values[k] for k in ADDON_KEYS}
    # The title goes into double-quoted YAML and JSON strings (manuscript,
    # CITATION.cff, .zenodo.json). A DESCRIPTION title may span lines, so
    # join them, then escape: JSON's escapes are valid in YAML double quotes.
    vals["title"] = json.dumps(" ".join(vals["title"].split()), ensure_ascii=False)[1:-1]
    plan = plan_layer(addon_dir, root, vals)
    if addon == "hpc":
        src = templates / "profiles" / ("%s.env" % (profile or DEFAULT_PROFILE))
        plan.append(PlannedFile(
            src=src,
            dest=Path(root) / SITE_ENV_EXAMPLE,
            content=render_text(src.read_text(encoding="utf-8"), vals).encode("utf-8"),
            executable=False,
        ))
    return plan


def add_addon(path: Path, addon: str, *, profile: Optional[str] = None) -> AddResult:
    """Add one add-on to an existing compendium. Existing files are kept as
    they are (reported in ``skipped``), so adding twice changes nothing."""
    root = Path(path)
    desc = root / "DESCRIPTION"
    if not desc.is_file():
        raise ValueError("%s has no DESCRIPTION; is this a compendium? Use `new` to start one, "
                         "or `adopt` to set up an existing project." % root)
    values = values_from_project(root)
    for key, name in (("package", "Package"), ("title", "Title")):
        if not values[key]:
            raise ValueError("DESCRIPTION has no %s field" % name)
    if addon in ADDON_MIN_SIZE and values["size"] not in SIZES:
        raise ValueError("DESCRIPTION declares no %s; run `adopt` first to record the size of "
                         "this project." % description.SIZE_FIELD)
    check_addons([addon], size=values["size"], profile=profile, hint="run grow --to %s first")
    written, skipped = apply_plan(plan_addon(root, addon, values, profile=profile),
                                  skip_existing=True)
    return AddResult(added=written, skipped=skipped, manual_steps=list(MANUAL_STEPS[addon]))
