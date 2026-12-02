#!/usr/bin/env python3
"""Scaffold and maintain R research compendia with a pinned Nix environment.

Usage:
  compendium.py new PATH --size {small,medium,large} --name PKG --title TITLE
                --author-given GIVEN --author-family FAMILY [--author-email EMAIL]
                [--addons ci,manuscript,sharing,hpc] [--profile {generic-slurm,csc}] [--demo]
  compendium.py grow PATH --to {medium,large}
  compendium.py add PATH {ci,manuscript,sharing,hpc} [--profile {generic-slurm,csc}]
  compendium.py adopt PATH --size {small,medium,large}
  compendium.py audit PATH [--json]

Exit status: 0 on success, 2 on a usage error or when files would be
overwritten (nothing is written then; the existing paths are printed).
audit exits 1 when it finds an error (warnings and info alone give 0).
Python 3.9+, standard library only.
"""
from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path
from typing import List, Optional

# Import compendium_lib from next to this file, also under `python3 -P/-I`.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from compendium_lib import addons as addons_mod  # noqa: E402
from compendium_lib import audit as audit_mod  # noqa: E402
from compendium_lib import description  # noqa: E402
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
    except (ValueError, OSError) as e:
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
        return _error(_encoding_problem(root / "DESCRIPTION", "grow") or str(e))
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
        return _error(_encoding_problem(root / "DESCRIPTION", "add") or str(e))
    for p in res.added:
        print("added %s" % p.relative_to(root).as_posix())
    for p in res.skipped:
        print("skipped %s (already exists, kept as is)" % p.relative_to(root).as_posix())
    print("\nManual steps:")
    for i, step in enumerate(res.manual_steps, 1):
        print("  %d. %s" % (i, step))
    return 0


def _encoding_problem(desc: Path, command: str) -> Optional[str]:
    """The refusal text when DESCRIPTION is not UTF-8 text (a declared latin1
    Encoding included), None when it reads fine or cannot be read."""
    convert = ("Convert it to UTF-8 first, for example with iconv -f latin1 -t utf-8 "
               "DESCRIPTION > DESCRIPTION.utf8, move that over DESCRIPTION, set Encoding: "
               "UTF-8, and run %s again." % command)
    try:
        raw = Path(desc).read_bytes()
    except OSError:
        return None
    if description.declares_latin1(raw):
        return "%s declares a latin1 Encoding; %s changed nothing. %s" % (desc, command, convert)
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        return "%s is not UTF-8 text; %s changed nothing. %s" % (desc, command, convert)
    return None


def cmd_adopt(args: argparse.Namespace) -> int:
    root = Path(args.path)
    desc = root / "DESCRIPTION"
    if not desc.is_file():
        return _error("%s has no DESCRIPTION; adopt records the size of a project that has "
                      "one. Create it first (Package, Title, Imports, Suggests, ...)." % root)
    try:
        # adopt rewrites DESCRIPTION as UTF-8, so it never touches a file in
        # another encoding (R37).
        problem = _encoding_problem(desc, "adopt")
        if problem:
            return _error(problem)
        description.set_size(desc, args.size)
    except (OSError, ValueError) as e:
        return _error("%s; adopt changed nothing." % e)
    print("%s: %s written to %s" % (description.SIZE_FIELD, args.size, desc))
    print("Next: compendium.py audit %s" % _quote(str(root)))
    return 0


def _plural(n: int, word: str) -> str:
    return "%d %s%s" % (n, word, "" if n == 1 or word == "info" else "s")


def format_report(report: audit_mod.AuditReport) -> str:
    lines = ["size: %s (%s)" % (report.size, report.size_source), ""]
    for f in report.findings:
        lines.append("%-8s %s%s" % (f.severity, f.code, "  " + f.path if f.path else ""))
        lines.append("         %s" % f.message)
        lines.append("         fix: %s" % f.fix)
        lines.append("")
    counts = {s: sum(f.severity == s for f in report.findings)
              for s in ("error", "warning", "info")}
    if report.findings:
        lines.append(", ".join(_plural(counts[s], s) for s in ("error", "warning", "info")))
    else:
        lines.append("no findings")
    return "\n".join(lines)


def cmd_audit(args: argparse.Namespace) -> int:
    try:
        report = audit_mod.audit(Path(args.path))
    except ValueError as e:
        return _error(str(e))
    if args.json:
        print(json.dumps(report.as_dict(), indent=2))  # ASCII: \u escapes
    else:
        # A file name that is not UTF-8 reaches us as surrogate escapes, which
        # no encoding can print: show them as \udcXX instead of failing.
        enc = getattr(sys.stdout, "encoding", None) or "utf-8"
        print(format_report(report).encode(enc, "backslashreplace").decode(enc))
    return 1 if report.has_errors else 0


def _quote(s: str) -> str:
    return shlex.quote(s)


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

    adopt = sub.add_parser("adopt", help="record the size of an existing project",
                           description="Write Config/compendium/size into the DESCRIPTION of "
                                       "the project in PATH and change nothing else. Confirm "
                                       "the size with the project's owner first.")
    adopt.add_argument("path", metavar="PATH")
    adopt.add_argument("--size", required=True, choices=SIZES)
    adopt.set_defaults(func=cmd_adopt)

    audit = sub.add_parser("audit", help="check a compendium against the model",
                           description="Check the project in PATH (read-only): size and "
                                       "layout, data kept out of git, the Nix environment, "
                                       "packages, container and targets store. Exit status 1 "
                                       "when there is an error.")
    audit.add_argument("path", metavar="PATH")
    audit.add_argument("--json", action="store_true",
                       help="print {size, size_source, findings: [...]} as JSON")
    audit.set_defaults(func=cmd_audit)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
