#!/usr/bin/env python3
"""Scaffold and maintain R research compendia with a pinned Nix environment.

Usage:
  compendium.py new PATH --size {small,medium,large} --name PKG --title TITLE
                --author-given GIVEN --author-family FAMILY [--author-email EMAIL]
                [--addons ci,manuscript,sharing,hpc] [--profile {generic-slurm,csc}] [--demo]
  compendium.py grow PATH --to {medium,large}
  compendium.py add PATH {ci,manuscript,sharing,hpc} [--profile {generic-slurm,csc}]

Exit status: 0 on success, 2 on a usage error or when files would be
overwritten (nothing is written then; the existing paths are printed).
Python 3.9+, standard library only.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

# Import compendium_lib from next to this file, also under `python3 -P/-I`.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from compendium_lib import addons as addons_mod  # noqa: E402
from compendium_lib import grow as grow_mod  # noqa: E402
from compendium_lib import scaffold  # noqa: E402
from compendium_lib.render import ConflictError  # noqa: E402
from compendium_lib.sizes import ADDONS, DEMO_PACKAGES, PROFILES, SIZES  # noqa: E402


def _error(msg: str) -> int:
    print("error: %s" % msg, file=sys.stderr)
    return 2


def cmd_new(args: argparse.Namespace) -> int:
    root = Path(args.path)
    # "ci, sharing" and "ci,,sharing," mean the same; order is kept, repeats dropped.
    addons = list(dict.fromkeys(a.strip() for a in (args.addons or "").split(",") if a.strip()))
    demo = DEMO_PACKAGES[args.size] if args.demo else None
    try:
        values = scaffold.build_values(
            package=args.name,
            title=args.title,
            author_given=args.author_given,
            author_family=args.author_family,
            author_email=args.author_email,
            size=args.size,
            # vegan goes through the same fields as every package, so DESCRIPTION
            # and default.nix agree.
            extra_imports=demo.imports if demo else (),
            extra_suggests=demo.suggests if demo else (),
        )
        created = scaffold.new_compendium(root, size=args.size, values=values,
                                          addons=addons, profile=args.profile,
                                          demo=args.demo)
    except ConflictError as e:
        for p in e.paths:
            print("exists: %s" % p)
        return _error("%d path(s) above already exist in %s; nothing was written. "
                      "Move them away or choose another directory." % (len(e.paths), root))
    except ValueError as e:
        return _error(str(e))
    for p in created:
        rel = p.relative_to(root).as_posix()
        print("created %s%s" % (rel, "/" if p.is_dir() else ""))
    if args.author_email is None:
        print("note: Authors@R has no e-mail. R CMD check (medium and large compendia) "
              "needs a maintainer e-mail: add email = \"...\" to the cre person in "
              "DESCRIPTION, or pass --author-email next time.", file=sys.stderr)
    print("\nNext steps:\n"
          "  cd %s\n"
          "  git init && git add -A && git commit -m \"Scaffold compendium\"\n"
          "  nix-shell --run \"Rscript data-raw/make_synthetic.R\"\n"
          "  nix-shell --run \"quarto render analysis/explore.qmd\"" % _quote(str(root)))
    if addons:
        print("\nAdd-on steps:")
        for addon in addons:
            for step in addons_mod.MANUAL_STEPS[addon]:
                print("  - [%s] %s" % (addon, step))
    return 0


def cmd_grow(args: argparse.Namespace) -> int:
    root = Path(args.path)
    try:
        res = grow_mod.grow(root, args.to)
    except (ValueError, OSError) as e:  # MissingLayer is a ValueError
        return _error(str(e))
    for p in res.added:
        print("added %s" % p.relative_to(root).as_posix())
    for p in res.skipped:
        print("skipped %s (already exists, kept as is)" % p.relative_to(root).as_posix())
    if res.packages_added:
        print("packages added to DESCRIPTION: %s" % ", ".join(res.packages_added))
    print("default.nix %s" % ("updated" if res.nix_edited else "not changed"))
    print("size is now %s\n\nManual steps:" % args.to)
    for i, step in enumerate(res.manual_steps, 1):
        print("  %d. %s" % (i, step))
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    root = Path(args.path)
    try:
        res = addons_mod.add_addon(root, args.addon, profile=args.profile)
    except (ValueError, OSError) as e:  # MissingLayer is a ValueError
        return _error(str(e))
    for p in res.added:
        print("added %s" % p.relative_to(root).as_posix())
    for p in res.skipped:
        print("skipped %s (already exists, kept as is)" % p.relative_to(root).as_posix())
    print("\nManual steps:")
    for i, step in enumerate(res.manual_steps, 1):
        print("  %d. %s" % (i, step))
    return 0


def _quote(s: str) -> str:
    return "'%s'" % s.replace("'", "'\\''") if any(c in s for c in " '\"$`\\") else s


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="compendium.py",
        description="Scaffold and maintain R research compendia with a pinned Nix environment.",
    )
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True

    new = sub.add_parser("new", help="scaffold a new compendium",
                         description="Scaffold a new compendium into PATH (created if missing). "
                                     "Refuses to overwrite any existing file.")
    new.add_argument("path", metavar="PATH")
    new.add_argument("--size", required=True, choices=SIZES)
    new.add_argument("--name", required=True, metavar="PKG",
                     help="R package name for DESCRIPTION (letters, digits, dots)")
    new.add_argument("--title", required=True, help="one-line title (DESCRIPTION, README)")
    new.add_argument("--author-given", required=True, metavar="GIVEN")
    new.add_argument("--author-family", required=True, metavar="FAMILY")
    new.add_argument("--author-email", metavar="EMAIL",
                     help="maintainer e-mail; R CMD check needs one for medium and large")
    new.add_argument("--addons", metavar="LIST",
                     help="comma-separated add-ons: %s (hpc needs --size large)" % ", ".join(ADDONS))
    new.add_argument("--profile", choices=PROFILES,
                     help="site profile for the hpc add-on (default: generic-slurm)")
    new.add_argument("--demo", action="store_true",
                     help="replace the placeholders with a worked example: vegan on synthetic "
                          "community data")
    new.set_defaults(func=cmd_new)

    grow = sub.add_parser("grow", help="move a compendium up to a larger size",
                          description="Add the files and packages of the larger size to the "
                                      "compendium in PATH. Never overwrites an existing file.")
    grow.add_argument("path", metavar="PATH")
    grow.add_argument("--to", required=True, choices=SIZES[1:])
    grow.set_defaults(func=cmd_grow)

    add = sub.add_parser("add", help="add an optional part to a compendium",
                         description="Add an add-on to the compendium in PATH. Never overwrites "
                                     "an existing file. hpc needs a large compendium.")
    add.add_argument("path", metavar="PATH")
    add.add_argument("addon", choices=ADDONS)
    add.add_argument("--profile", choices=PROFILES,
                     help="site profile for the hpc add-on (default: generic-slurm); written "
                          "to hpc/site.env.example")
    add.set_defaults(func=cmd_add)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
