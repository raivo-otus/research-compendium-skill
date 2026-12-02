from __future__ import annotations

import datetime
import re
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

from compendium_lib import grow as grow_mod
from compendium_lib import scaffold
from compendium_lib.description import get_size, parse_pkg_list, read_dcf, set_field
from compendium_lib.grow import MANUAL_STEPS, GrowResult, grow, values_from_project
from compendium_lib.nixenv import NoMarkers, RPKGS_BEGIN, RPKGS_END, r_to_nix, read_rpkgs
from compendium_lib.render import render_text

from .test_new import AUTHOR, CLI, NEW_ARGS, TEMPLATES, TmpDirTest, run_cli, tree

MEDIUM_NEW = ["--size", "medium"] + NEW_ARGS[2:]


class GrowTest(TmpDirTest):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "proj"
        r = run_cli("new", self.root, *NEW_ARGS, "--author-email", "jane@example.org")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_grow_small_to_medium_adds_files_and_packages(self):
        r = grow(self.root, "medium")
        self.assertIsInstance(r, GrowResult)
        self.assertIn(self.root / "R/object_summary.R", r.added)
        self.assertEqual(sorted(r.packages_added), ["pkgload", "testthat"])
        self.assertEqual(get_size(self.root / "DESCRIPTION"), "medium")
        self.assertTrue(r.nix_edited)
        self.assertEqual(r.skipped, [])
        f = read_dcf(self.root / "DESCRIPTION")
        self.assertEqual(f["Roxygen"], "list(markdown = TRUE)")
        self.assertEqual(parse_pkg_list(f["Suggests"]),
                         ["here", "knitr", "pkgload", "rmarkdown", "testthat"])
        rp = read_rpkgs((self.root / "default.nix").read_text())
        self.assertEqual(rp.names, ["here", "knitr", "pkgload", "rmarkdown", "testthat"])
        self.assertEqual(r.manual_steps, MANUAL_STEPS["medium"])

    def test_grow_keeps_small_files_untouched(self):
        before = {p: (self.root / p).read_bytes() for p in
                  (".gitignore", ".Rbuildignore", "README.md", "analysis/explore.qmd")}
        grow(self.root, "medium")
        for p, b in before.items():
            self.assertEqual((self.root / p).read_bytes(), b, p)

    def test_grow_skips_existing(self):
        (self.root / "R").mkdir()
        mine = self.root / "R/object_summary.R"
        mine.write_text("# mine\n")
        r = grow(self.root, "medium")
        self.assertEqual(mine.read_text(), "# mine\n")
        self.assertIn(mine, r.skipped)
        self.assertNotIn(mine, r.added)

    def test_grow_requires_declared_size(self):
        text = (self.root / "DESCRIPTION").read_text()
        (self.root / "DESCRIPTION").write_text(
            "".join(ln for ln in text.splitlines(True) if "compendium/size" not in ln))
        with self.assertRaises(ValueError) as cm:
            grow(self.root, "medium")
        self.assertIn("adopt", str(cm.exception))

    def test_grow_rejects_same_or_smaller(self):
        with self.assertRaises(ValueError):
            grow(self.root, "small")
        grow(self.root, "medium")
        for to in ("medium", "small"):
            with self.assertRaises(ValueError):
                grow(self.root, to)
        with self.assertRaises(ValueError):
            grow(self.root, "huge")

    def test_grow_without_markers_leaves_default_nix(self):
        nix = self.root / "default.nix"
        text = "".join(ln for ln in nix.read_text().splitlines(True)
                       if RPKGS_BEGIN not in ln and RPKGS_END not in ln)
        nix.write_text(text)
        r = grow(self.root, "medium")
        self.assertEqual(nix.read_text(), text)
        self.assertFalse(r.nix_edited)
        self.assertIn("pkgload", r.manual_steps[0])
        self.assertIn("testthat", r.manual_steps[0])
        self.assertIn("default.nix", r.manual_steps[0])
        self.assertEqual(r.manual_steps[1:], MANUAL_STEPS["medium"])
        self.assertEqual(sorted(r.packages_added), ["pkgload", "testthat"])

    def test_grow_keeps_existing_roxygen_field(self):
        set_field(self.root / "DESCRIPTION", "Roxygen", "list(markdown = FALSE)")
        grow(self.root, "medium")
        self.assertEqual(read_dcf(self.root / "DESCRIPTION")["Roxygen"], "list(markdown = FALSE)")

    def test_grow_to_missing_layer_is_a_clear_error(self):
        # An install without the large templates must refuse before writing anything.
        fake = self.tmp / "templates"
        for layer in ("small", "medium"):
            shutil.copytree(TEMPLATES / layer, fake / layer)
        before = tree(self.root)
        with mock.patch.object(grow_mod, "TEMPLATES_DIR", fake):
            with self.assertRaises(scaffold.MissingLayer):
                grow(self.root, "large")
        self.assertEqual(get_size(self.root / "DESCRIPTION"), "small")
        self.assertEqual(tree(self.root), before)

    def test_new_medium_equals_grown_small(self):
        other = self.tmp / "direct"
        r = run_cli("new", other, *MEDIUM_NEW, "--author-email", "jane@example.org")
        self.assertEqual(r.returncode, 0, r.stderr)
        grow(self.root, "medium")
        self.assertEqual(tree(self.root), tree(other))
        a, b = read_dcf(self.root / "DESCRIPTION"), read_dcf(other / "DESCRIPTION")
        for field in ("Imports", "Suggests"):
            self.assertEqual(parse_pkg_list(a.get(field, "")), parse_pkg_list(b.get(field, "")))
        self.assertEqual(a["Roxygen"], b["Roxygen"])
        self.assertEqual(a["Config/compendium/size"], b["Config/compendium/size"])
        self.assertEqual(read_rpkgs((self.root / "default.nix").read_text()).names,
                         read_rpkgs((other / "default.nix").read_text()).names)
        for rel in ("R/object_summary.R", "man/object_summary.Rd", "NAMESPACE",
                    "tests/testthat.R", "tests/testthat/test-object_summary.R",
                    "analysis/summary.qmd"):
            self.assertEqual((self.root / rel).read_bytes(), (other / rel).read_bytes(), rel)


class MediumTemplateTest(TmpDirTest):
    def test_values_from_project(self):
        root = self.tmp / "proj"
        run_cli("new", root, *NEW_ARGS)
        self.assertEqual(values_from_project(root), {
            "package": "examplepkg", "title": "An Example Analysis",
            "year": str(datetime.date.today().year), "size": "small",
            "image_name": "examplepkg",
        })

    def test_layer_templates_render_with_grow_values_only(self):
        # `grow` can only offer what values_from_project returns, so medium and
        # large templates may use no other placeholder.
        root = self.tmp / "proj"
        run_cli("new", root, *NEW_ARGS)
        keys = values_from_project(root)
        for layer, at_least in (("medium", 6), ("large", 5)):
            files = [p for p in (TEMPLATES / layer).rglob("*") if p.is_file()]
            self.assertGreaterEqual(len(files), at_least, layer)
            for p in files:
                render_text(p.read_text(), keys)  # UnknownPlaceholder would raise

    def test_medium_file_set(self):
        got = sorted(p.relative_to(TEMPLATES / "medium").as_posix()
                     for p in (TEMPLATES / "medium").rglob("*") if p.is_file())
        self.assertEqual(got, [
            "NAMESPACE", "R/object_summary.R", "analysis/summary.qmd",
            "man/object_summary.Rd", "tests/testthat.R", "tests/testthat/test-object_summary.R",
        ])

    def test_medium_template_contents(self):
        m = TEMPLATES / "medium"
        self.assertIn("export(object_summary)", (m / "NAMESPACE").read_text())
        fn = (m / "R/object_summary.R").read_text()
        self.assertIn("class = class(x)[1]", fn)
        self.assertIn("utils::object.size(x)", fn)
        self.assertIn("@export", fn)
        t = (m / "tests/testthat.R").read_text()
        for s in ("library(testthat)", "library({{package}})", 'test_check("{{package}}")'):
            self.assertIn(s, t)
        q = (m / "analysis/summary.qmd").read_text()
        self.assertIn("pkgload::load_all(here::here(), quiet = TRUE)", q)
        self.assertIn("object_summary(", q)
        self.assertIn('here::here("data", "dataset.rds")', q)

    def test_build_values_medium_sets_roxygen(self):
        kw = dict(package="examplepkg", title="T", author_given="Jane", author_family="Doe",
                  author_email=None)
        self.assertEqual(scaffold.build_values(size="small", **kw)["roxygen_field"], "")
        for size in ("medium", "large"):
            self.assertEqual(scaffold.build_values(size=size, **kw)["roxygen_field"],
                             "Roxygen: list(markdown = TRUE)")


class GrowCliTest(TmpDirTest):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "proj"
        run_cli("new", self.root, *NEW_ARGS, "--author-email", "jane@example.org")

    def test_cli_grow_prints_summary(self):
        r = run_cli("grow", self.root, "--to", "medium")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("R/object_summary.R", r.stdout)
        self.assertIn("pkgload", r.stdout)
        self.assertRegex(r.stdout, r"(?m)^\s*1\. ")
        self.assertIn("roxygenise", r.stdout)

    def test_cli_grow_errors_exit_2(self):
        self.assertEqual(run_cli("grow", self.root, "--to", "small").returncode, 2)
        r = run_cli("grow", self.tmp / "nothing", "--to", "medium")
        self.assertEqual(r.returncode, 2)
        self.assertIn("error:", r.stderr)
        self.assertEqual(run_cli("grow", self.root, "--to", "huge").returncode, 2)

    def test_cli_grow_and_add_refuse_latin1_description(self):
        desc = self.root / "DESCRIPTION"
        desc.write_bytes(desc.read_bytes() + "Encoding: latin1\nNote: caf\xe9\n".encode("latin-1"))
        before = tree(self.root)
        content = desc.read_bytes()
        for args in (("grow", self.root, "--to", "medium"), ("add", self.root, "sharing")):
            with self.subTest(command=args[0]):
                r = run_cli(*args)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn("Convert it to UTF-8", r.stderr)
                self.assertIn("declares a latin1 Encoding", r.stderr)
                self.assertIn("%s changed nothing" % args[0], r.stderr)
                self.assertNotIn("codec", r.stderr)
                self.assertEqual(tree(self.root), before)
                self.assertEqual(desc.read_bytes(), content)


if __name__ == "__main__":
    unittest.main()
