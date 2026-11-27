#!/usr/bin/env python3
"""Scaffold and maintain R research compendia with a pinned Nix environment.

Usage:
  compendium.py new PATH --size {small,medium,large} --name PKG --title TITLE
                --author-given GIVEN --author-family FAMILY [--author-email EMAIL]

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

from compendium_lib import scaffold  # noqa: E402
from compendium_lib.render import ConflictError  # noqa: E402
from compendium_lib.sizes import SIZES  # noqa: E402


def _error(msg: str) -> int:
    print("error: %s" % msg, file=sys.stderr)
    return 2


def cmd_new(args: argparse.Namespace) -> int:
    root = Path(args.path)
    try:
        values = scaffold.build_values(
            package=args.name,
            title=args.title,
            author_given=args.author_given,
            author_family=args.author_family,
            author_email=args.author_email,
            size=args.size,
        )
        created = scaffold.new_compendium(root, size=args.size, values=values)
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
    new.set_defaults(func=cmd_new)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
