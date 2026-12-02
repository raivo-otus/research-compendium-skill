from __future__ import annotations

import contextlib
import datetime
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from compendium_lib import scaffold
from compendium_lib.description import parse_pkg_list, read_dcf
from compendium_lib.nixenv import env_shape, r_to_nix, read_rpkgs
from compendium_lib.sizes import DEV_ONLY, SIZES, packages_for, required_files

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "research-compendium"
CLI = SKILL / "scripts" / "compendium.py"
TEMPLATES = SKILL / "templates"

# Stricter than the renderer: any {{word}} left behind is a bug.
PLACEHOLDER = re.compile(r"\{\{\s*\w+\s*\}\}")

SMALL_TREE = sorted([
    ".Rbuildignore", ".envrc", ".gitignore", "DESCRIPTION", "LICENSE", "LICENSE.md",
    "README.md", "analysis/explore.qmd", "data-raw/README.md", "data-raw/make_data.R",
    "data-raw/make_synthetic.R", "data/", "default.nix", "shell.nix",
])

AUTHOR = ["--author-given", "Jane", "--author-family", "Doe"]
NEW_ARGS = ["--size", "small", "--name", "examplepkg", "--title", "An Example Analysis"] + AUTHOR


def run_cli(*args):
    return subprocess.run(
        [sys.executable, str(CLI)] + [str(a) for a in args],
        capture_output=True, text=True,
    )


def tree(root: Path):
    """Relative paths of files, plus empty directories with a trailing slash."""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        d = Path(dirpath)
        for f in filenames:
            out.append((d / f).relative_to(root).as_posix())
        if d != root and not dirnames and not filenames:
            out.append(d.relative_to(root).as_posix() + "/")
    return sorted(out)


def load_cli_module():
    spec = importlib.util.spec_from_file_location("compendium_cli", CLI)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TmpDirTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = Path(self._td.name)


class NewSmallTest(TmpDirTest):
    """One small compendium scaffolded through the CLI, inspected by several tests."""

    def setUp(self):
        super().setUp()
        self.root = self.tmp / "proj"
        r = run_cli("new", self.root, *NEW_ARGS, "--author-email", "jane@example.org")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.out = r.stdout

    def test_new_small_file_list(self):
        self.assertEqual(tree(self.root), SMALL_TREE)
        for rel in required_files("small"):
            p = self.root / rel.rstrip("/")
            self.assertTrue(p.is_dir() if rel.endswith("/") else p.is_file(), rel)

    def test_new_small_description_fields(self):
        f = read_dcf(self.root / "DESCRIPTION")
        self.assertEqual(f["Config/compendium/size"], "small")
        self.assertEqual(parse_pkg_list(f["Suggests"]), ["here", "knitr", "rmarkdown"])
        self.assertNotIn("Imports", f)
        self.assertNotIn("Roxygen", f)
        self.assertEqual(f["Package"], "examplepkg")
        self.assertEqual(f["Title"], "An Example Analysis")
        self.assertEqual(f["Version"], "0.0.0.9000")
        self.assertEqual(f["License"], "MIT + file LICENSE")
        self.assertEqual(f["Encoding"], "UTF-8")
        self.assertTrue(f["Description"].endswith("."))
        self.assertEqual(
            f["Authors@R"].strip(),
            'person("Jane", "Doe", email = "jane@example.org", role = c("aut", "cre"))',
        )

    def test_new_small_rpkgs_match_description(self):
        suggests = parse_pkg_list(read_dcf(self.root / "DESCRIPTION")["Suggests"])
        rp = read_rpkgs((self.root / "default.nix").read_text())
        self.assertTrue(rp.marked)
        self.assertEqual(rp.names, [r_to_nix(p) for p in suggests])

    def test_devonly_matches_sizes(self):
        text = (self.root / "default.nix").read_text()
        m = re.search(r"devOnly\s*=\s*builtins\.attrValues\s*\{\s*inherit\s*\(pkgs\.rPackages\)(.*?);", text, re.S)
        self.assertIsNotNone(m)
        names = [ln.split("#", 1)[0].strip() for ln in m.group(1).splitlines()]
        self.assertEqual([n for n in names if n], list(DEV_ONLY))

    def test_default_nix_shape_and_pin(self):
        text = (self.root / "default.nix").read_text()
        pin = json.loads((TEMPLATES / "pin.json").read_text())
        self.assertIn("{ system ? builtins.currentSystem }:", text)
        self.assertIn("archive/%s.tar.gz" % pin["rev"], text)
        self.assertIn('sha256 = "%s";' % pin["sha256"], text)
        shape = env_shape(text)
        self.assertTrue(shape.is_function)
        self.assertFalse(shape.single_shell)
        self.assertEqual(shape.exports, {"pkgs", "rpkgs", "devOnly", "system_packages", "shell"})
        self.assertIn('R_LIBS_USER = "/dev/null/disabled-user-library";', text)
        # Machine-local nixpkgs config (allowBroken, packageOverrides) must not apply.
        self.assertRegex(text, r"\{\s*inherit system;(?:\s*#[^\n]*)*\s*config = \{ \};")
        shell = (self.root / "shell.nix").read_text()
        self.assertIn("(import ./default.nix { }).shell", shell)

    def test_no_placeholder_left(self):
        for p in self.root.rglob("*"):
            if p.is_file():
                self.assertIsNone(PLACEHOLDER.search(p.read_text()), p)

    def test_license_files(self):
        year = str(datetime.date.today().year)
        lic = (self.root / "LICENSE").read_text()
        self.assertEqual(lic, "YEAR: %s\nCOPYRIGHT HOLDER: Jane Doe\n" % year)
        md = (self.root / "LICENSE.md").read_text()
        self.assertIn("MIT License", md)
        self.assertIn("Copyright (c) %s Jane Doe" % year, md)

    def test_readme_sections(self):
        text = (self.root / "README.md").read_text()
        self.assertTrue(text.startswith("# An Example Analysis\n"))
        for heading in ("About", "Layout", "Environment", "Data", "Running", "Licence", "Citation"):
            self.assertRegex(text, r"(?m)^## %s$" % heading)
        self.assertIn(scaffold.LAYOUT_TREES["small"], text)
        self.assertIn("Rscript data-raw/make_synthetic.R", text)

    def test_data_convention(self):
        synth = (self.root / "data-raw/make_synthetic.R").read_text()
        self.assertIn("set.seed(1)", synth)
        self.assertIn('"data-raw/raw.csv"', synth)
        self.assertIn('source("data-raw/make_data.R")', synth)
        self.assertNotIn("invisible(file.copy", synth)  # a failed copy must stop the script
        self.assertIn("if (!file.copy(", synth)
        make = (self.root / "data-raw/make_data.R").read_text()
        self.assertIn('"data-raw/raw.csv"', make)
        self.assertIn('"data/dataset.rds"', make)
        self.assertIn("make_synthetic.R", make)
        qmd = (self.root / "analysis/explore.qmd").read_text()
        self.assertIn('here::here("data", "dataset.rds")', qmd)

    def test_gitignore_rules(self):
        if shutil.which("git") is None:
            self.skipTest("git not available")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)

        def ignored(rel):
            r = subprocess.run(["git", "-C", str(self.root), "check-ignore", "-q", rel])
            self.assertIn(r.returncode, (0, 1), rel)
            return r.returncode == 0

        for rel in ("data/dataset.rds", "data-raw/raw.csv", "data-raw/sub/x.csv.gz",
                    "data-raw/notes.txt", "result", "result-image", "analysis/explore.html",
                    "analysis/explore_files/x.js", "_targets/meta/meta", "hpc/site.env",
                    "app.sif", ".direnv/x", "analysis/_freeze/x", "analysis/.quarto/x",
                    "analysis/explore.pdf", "analysis/explore.docx",
                    "manuscript/manuscript.pdf", "examplepkg_0.0.0.9000.tar.gz",
                    "examplepkg.Rcheck/00check.log", ".Rhistory"):
            self.assertTrue(ignored(rel), rel)
        for rel in ("data-raw/make_data.R", "data-raw/make_synthetic.R", "data-raw/README.md",
                    "data-raw/MANIFEST.sha256", "results/table.csv", "analysis/explore.qmd",
                    "R/functions.R", "hpc/site.env.example", "DESCRIPTION", "default.nix",
                    "manuscript/manuscript.qmd"):
            self.assertFalse(ignored(rel), rel)

    def test_gitignore_covers_a_data_symlink(self):
        # data/ as a link to scratch storage (R36): ignored like the folder.
        if shutil.which("git") is None:
            self.skipTest("git not available")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        store = self.tmp / "scratch"
        store.mkdir()
        shutil.rmtree(self.root / "data")
        (self.root / "data").symlink_to(store)
        r = subprocess.run(["git", "-C", str(self.root), "check-ignore", "-q", "--no-index",
                            "data"])
        self.assertEqual(r.returncode, 0)
        self.assertIn("\n/data\n", (self.root / ".gitignore").read_text())

    def test_rbuildignore_patterns(self):
        lines = [ln for ln in (self.root / ".Rbuildignore").read_text().splitlines() if ln]
        self.assertIn(r"^result(-.*)?$", lines)
        self.assertNotIn(r"^README\.md$", lines)
        # R CMD build treats every non-empty line (comments too) as a Perl regex.
        pats = [re.compile(ln, re.IGNORECASE) for ln in lines]

        def excluded(rel):
            return any(p.search(rel) for p in pats)

        for rel in ("data", "data-raw", "analysis", "manuscript", "hpc", "_targets", "_targets.R",
                    "_targets.yaml", "default.nix", "shell.nix", "container.nix", ".envrc",
                    ".direnv", ".github", "result", "result-image", "CITATION.cff",
                    ".zenodo.json", "LICENSE.md", "examplepkg.sif"):
            self.assertTrue(excluded(rel), rel)
        for rel in ("DESCRIPTION", "NAMESPACE", "LICENSE", "README.md", "R", "R/functions.R",
                    "man", "man/f.Rd", "tests", "tests/testthat.R", "tests/testthat/test-f.R",
                    "results", "inst/CITATION"):
            self.assertFalse(excluded(rel), rel)

    def test_stdout_lists_created_files(self):
        self.assertIn("DESCRIPTION", self.out)
        self.assertIn("data-raw/make_synthetic.R", self.out)


class NewCliTest(TmpDirTest):
    def test_new_conflict_writes_nothing(self):
        root = self.tmp / "proj"
        root.mkdir()
        (root / "README.md").write_text("mine\n")
        r = run_cli("new", root, *NEW_ARGS)
        self.assertEqual(r.returncode, 2)
        self.assertIn("README.md", r.stdout)
        self.assertEqual(tree(root), ["README.md"])
        self.assertEqual((root / "README.md").read_text(), "mine\n")

    def test_new_conflict_parent_is_file(self):
        root = self.tmp / "proj"
        root.mkdir()
        (root / "analysis").write_text("not a directory\n")
        r = run_cli("new", root, *NEW_ARGS)
        self.assertEqual(r.returncode, 2)
        self.assertIn("analysis", r.stdout)
        self.assertEqual(tree(root), ["analysis"])

    def test_new_into_existing_dir_keeps_other_files(self):
        root = self.tmp / "proj"
        (root / "data").mkdir(parents=True)
        (root / "data" / "keep.rds").write_text("x")
        (root / "notes.txt").write_text("y")
        r = run_cli("new", root, *NEW_ARGS)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((root / "data" / "keep.rds").read_text(), "x")
        self.assertEqual((root / "notes.txt").read_text(), "y")
        self.assertTrue((root / "DESCRIPTION").is_file())

    def test_new_target_is_a_file(self):
        target = self.tmp / "file.txt"
        target.write_text("x")
        r = run_cli("new", target, *NEW_ARGS)
        self.assertEqual(r.returncode, 2)
        self.assertIn("not a directory", r.stderr)

    def test_new_path_with_spaces(self):
        root = self.tmp / "My Projects" / "first study"
        r = run_cli("new", root, *NEW_ARGS)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(tree(root), SMALL_TREE)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root can write anywhere")
    def test_new_unwritable_parent_is_error_exit_2(self):
        parent = self.tmp / "locked"
        parent.mkdir()
        parent.chmod(0o500)
        self.addCleanup(parent.chmod, 0o700)
        r = run_cli("new", parent / "proj", *NEW_ARGS)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertTrue(r.stderr.startswith("error:"), r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(os.listdir(parent), [])

    def test_next_steps_quote_shell_metacharacters(self):
        root = self.tmp / "a&b (c);d"
        r = run_cli("new", root, *NEW_ARGS)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("cd '%s'\n" % root, r.stdout)
        cli = load_cli_module()
        self.assertEqual(cli._quote("plain/path-1.2"), "plain/path-1.2")
        self.assertEqual(cli._quote("it's"), "'it'\"'\"'s'")

    def test_new_invalid_package_name(self):
        root = self.tmp / "proj"
        args = list(NEW_ARGS)
        args[args.index("--name") + 1] = "2abc"
        r = run_cli("new", root, *args)
        self.assertEqual(r.returncode, 2)
        self.assertIn("2abc", r.stderr)
        self.assertFalse(root.exists())

    def test_new_unknown_size_is_usage_error(self):
        r = run_cli("new", self.tmp / "proj", *(["--size", "huge"] + NEW_ARGS[2:]))
        self.assertEqual(r.returncode, 2)

    def test_new_without_email_notes_maintainer(self):
        root = self.tmp / "proj"
        r = run_cli("new", root, *NEW_ARGS)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(read_dcf(root / "DESCRIPTION")["Authors@R"].strip(),
                         'person("Jane", "Doe", role = c("aut", "cre"))')
        self.assertIn("R CMD check", r.stderr)
        self.assertIn("--author-email", r.stderr)

    def test_missing_layer_is_a_clear_error(self):
        fake = self.tmp / "templates"
        shutil.copytree(TEMPLATES / "small", fake / "small")
        shutil.copy(TEMPLATES / "pin.json", fake / "pin.json")
        root = self.tmp / "proj"
        cli = load_cli_module()
        err = io.StringIO()
        with mock.patch.object(scaffold, "TEMPLATES_DIR", fake), \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(["new", str(root), "--size", "medium"] + NEW_ARGS[2:])
        self.assertEqual(code, 2)
        self.assertIn("medium", err.getvalue())
        self.assertFalse(root.exists())


class BuildValuesTest(unittest.TestCase):
    KW = dict(package="examplepkg", title="An Example Analysis", author_given="Jane",
              author_family="Doe", author_email=None, size="small")

    def test_keys(self):
        v = scaffold.build_values(**self.KW)
        self.assertEqual(set(v), {
            "package", "title", "authors_r", "license_holder", "year", "size", "nixpkgs_rev",
            "nixpkgs_sha256", "imports_field", "suggests_field", "roxygen_field", "rpkgs_block",
            "layout_tree", "image_name",
        })
        self.assertEqual(v["image_name"], "examplepkg")
        self.assertEqual(v["license_holder"], "Jane Doe")
        self.assertEqual(v["year"], str(datetime.date.today().year))
        self.assertEqual(v["roxygen_field"], "")
        self.assertEqual(v["imports_field"], "")
        self.assertEqual(v["layout_tree"], scaffold.LAYOUT_TREES["small"])

    def test_package_names(self):
        for bad in ("2abc", "a", "abc.", "ab-c", "ab_c", "", "ab c"):
            kw = dict(self.KW, package=bad)
            with self.assertRaises(ValueError, msg=bad):
                scaffold.build_values(**kw)
        for good in ("ab", "my.pkg", "Pkg2", "a1"):
            self.assertEqual(scaffold.build_values(**dict(self.KW, package=good))["package"], good)

    def test_unknown_size(self):
        with self.assertRaises(ValueError):
            scaffold.build_values(**dict(self.KW, size="huge"))

    def test_extra_packages_and_dots(self):
        v = scaffold.build_values(**dict(self.KW, extra_imports=("data.table",),
                                         extra_suggests=("data.table", "vegan")))
        self.assertEqual(v["imports_field"], "Imports:\n    data.table")
        self.assertEqual(v["suggests_field"], "Suggests:\n    here,\n    knitr,\n    rmarkdown,\n    vegan")
        names = [ln.strip() for ln in v["rpkgs_block"].splitlines()]
        self.assertEqual(names, ["data_table", "here", "knitr", "rmarkdown", "vegan"])

    def test_authors_r_escapes(self):
        v = scaffold.build_values(**dict(self.KW, author_given='Ja"ne', author_family="D\\oe",
                                         author_email="jane@example.org"))
        self.assertEqual(v["authors_r"],
                         'person("Ja\\"ne", "D\\\\oe", email = "jane@example.org", role = c("aut", "cre"))')

    def test_rejects_newlines_and_blank_names(self):
        for field in ("title", "author_given", "author_family"):
            for bad in ("", "  ", "a\nb"):
                with self.assertRaises(ValueError, msg=(field, bad)):
                    scaffold.build_values(**dict(self.KW, **{field: bad}))
        with self.assertRaises(ValueError):
            scaffold.build_values(**dict(self.KW, author_email="not-an-address"))

    def test_layout_trees_for_every_size(self):
        self.assertEqual(set(scaffold.LAYOUT_TREES), set(SIZES))
        trees = scaffold.LAYOUT_TREES
        self.assertNotIn("├── R/", trees["small"])
        self.assertIn("├── R/", trees["medium"])
        self.assertNotIn("_targets.R", trees["medium"])
        for name in ("_targets.R", "_targets.yaml", "container.nix"):
            self.assertIn(name, trees["large"])
        for t in trees.values():
            self.assertIn("hpc", t)  # the add-on line mentions it
            self.assertNotIn("├── hpc/", t)

    def test_packages_follow_size(self):
        for size in SIZES:
            v = scaffold.build_values(**dict(self.KW, size=size))
            self.assertEqual(v["size"], size)
            names = [ln.strip() for ln in v["rpkgs_block"].splitlines()]
            self.assertEqual(names, sorted(r_to_nix(p) for p in packages_for(size).suggests))


class PinAndTemplateTest(unittest.TestCase):
    def test_pin_json(self):
        pin = json.loads((TEMPLATES / "pin.json").read_text())
        self.assertRegex(pin["rev"], r"^[0-9a-f]{40}$")
        self.assertRegex(pin["sha256"], r"^[0-9abcdfghijklmnpqrsvwxyz]{52}$")
        self.assertEqual(pin["branch"], "nixpkgs-26.05-darwin")
        datetime.date.fromisoformat(pin["date"])

    def test_no_package_install_calls_in_templates(self):
        # The audit flags these in analysis code; clean scaffolds must not contain them.
        bad = ("install.packages(", "renv::", "pak::", "remotes::install_")
        scanned = 0
        for p in TEMPLATES.rglob("*"):
            rel = p.relative_to(TEMPLATES).parts
            if not p.is_file() or len(rel) < 2:
                continue
            inner = rel[1:] if rel[0] in SIZES else rel[2:]  # skip layer / addons/<name> / demo/<size>
            if inner and (inner[0] in ("R", "analysis", "data-raw", "manuscript")
                          or inner[0] == "_targets.R"):
                scanned += 1
                text = p.read_text()
                for s in bad:
                    self.assertNotIn(s, text, "%s contains %s" % (p, s))
        self.assertGreater(scanned, 0)


if __name__ == "__main__":
    unittest.main()
