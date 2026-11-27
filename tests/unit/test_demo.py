from __future__ import annotations

import unittest

from compendium_lib import scaffold
from compendium_lib.description import parse_pkg_list, read_dcf
from compendium_lib.nixenv import read_rpkgs
from compendium_lib.sizes import DEMO_PACKAGES, DEMO_REMOVES, PackageSet

from .test_new import AUTHOR, PLACEHOLDER, TEMPLATES, TmpDirTest, run_cli, tree

EMAIL = ["--author-email", "jane@example.org"]


def new_demo(test, size, *extra):
    root = test.tmp / ("demo-" + size)
    r = run_cli("new", root, "--size", size, "--name", "examplepkg", "--title", "A Demo",
                *AUTHOR, *EMAIL, "--demo", *extra)
    test.assertEqual(r.returncode, 0, r.stderr)
    return root


def fields(root):
    f = read_dcf(root / "DESCRIPTION")
    return parse_pkg_list(f.get("Imports", "")), parse_pkg_list(f.get("Suggests", ""))


class DemoSizesTest(unittest.TestCase):
    def test_tables(self):
        self.assertEqual(DEMO_PACKAGES, {"small": PackageSet((), ("vegan",)),
                                         "medium": PackageSet(("vegan",), ()),
                                         "large": PackageSet(("vegan",), ())})
        self.assertEqual(DEMO_REMOVES["large"], DEMO_REMOVES["medium"])
        self.assertEqual(sorted(DEMO_REMOVES["medium"]), [
            "R/object_summary.R", "analysis/summary.qmd", "man/object_summary.Rd",
            "tests/testthat/test-object_summary.R"])


class DemoSmallTest(TmpDirTest):
    def test_demo_small_packages(self):
        root = new_demo(self, "small")
        imports, suggests = fields(root)
        self.assertEqual(imports, [])
        self.assertIn("vegan", suggests)
        self.assertIn("vegan", read_rpkgs((root / "default.nix").read_text()).names)

    def test_small_files_replaced(self):
        root = new_demo(self, "small")
        self.assertIn("counts.csv", (root / "data-raw/make_synthetic.R").read_text())
        self.assertIn("adonis2", (root / "analysis/explore.qmd").read_text())

    def test_no_placeholder_left(self):
        for size in ("small", "medium", "large"):
            root = new_demo(self, size)
            for p in root.rglob("*"):
                if p.is_file():
                    self.assertIsNone(PLACEHOLDER.search(p.read_text()), p)


class DemoMediumTest(TmpDirTest):
    def test_demo_medium_vegan_in_imports(self):
        root = new_demo(self, "medium")
        imports, suggests = fields(root)
        self.assertEqual(imports, ["vegan"])
        self.assertNotIn("vegan", suggests)
        self.assertIn("vegan", read_rpkgs((root / "default.nix").read_text()).names)

    def test_demo_medium_has_no_object_summary(self):
        root = new_demo(self, "medium")
        files = tree(root)
        for rel in DEMO_REMOVES["medium"]:
            self.assertNotIn(rel, files)
        for rel in ("R/diversity.R", "man/alpha_shannon.Rd", "man/beta_bray.Rd",
                    "man/test_treatment.Rd", "NAMESPACE", "tests/testthat/test-diversity.R",
                    "analysis/explore.qmd"):
            self.assertIn(rel, files)
        self.assertNotIn("object_summary", (root / "NAMESPACE").read_text())

    def test_namespace_exports_functions(self):
        ns = (new_demo(self, "medium") / "NAMESPACE").read_text()
        for fn in ("alpha_shannon", "beta_bray", "test_treatment"):
            self.assertIn("export(%s)" % fn, ns)


class DemoLargeTest(TmpDirTest):
    def test_large_demo(self):
        root = new_demo(self, "large", "--addons", "ci")
        imports, _ = fields(root)
        self.assertEqual(imports, ["vegan"])
        files = tree(root)
        self.assertIn(".github/workflows/check.yml", files)
        self.assertNotIn("R/object_summary.R", files)
        t = (root / "_targets.R").read_text()
        for name in ("data_file", "dataset", "alpha", "beta", "permanova"):
            self.assertIn("tar_target(%s," % name, t)
        self.assertIn("COMPENDIUM_WORKERS", t)
        self.assertIn("tar_source()", t)
        q = (root / "analysis/results.qmd").read_text()
        self.assertIn("tar_read(alpha)", q)
        self.assertIn("tar_read(permanova)", q)

    def test_demo_does_not_touch_files_without_demo(self):
        root = self.tmp / "plain"
        r = run_cli("new", root, "--size", "large", "--name", "examplepkg", "--title", "T",
                    *AUTHOR, *EMAIL)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("R/object_summary.R", tree(root))
        self.assertNotIn("vegan", (root / "DESCRIPTION").read_text())


class DemoCliTest(TmpDirTest):
    def test_demo_rejected_by_grow(self):
        root = self.tmp / "p"
        self.assertEqual(run_cli("new", root, "--size", "small", "--name", "examplepkg",
                                 "--title", "T", *AUTHOR).returncode, 0)
        r = run_cli("grow", root, "--to", "medium", "--demo")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--demo", r.stderr)

    def test_demo_rejected_by_add(self):
        root = self.tmp / "p"
        self.assertEqual(run_cli("new", root, "--size", "small", "--name", "examplepkg",
                                 "--title", "T", *AUTHOR).returncode, 0)
        r = run_cli("add", root, "ci", "--demo")
        self.assertEqual(r.returncode, 2)

    def test_demo_conflict_writes_nothing(self):
        root = self.tmp / "p"
        (root / "data-raw").mkdir(parents=True)
        (root / "data-raw/make_data.R").write_text("# mine\n")
        r = run_cli("new", root, "--size", "medium", "--name", "examplepkg", "--title", "T",
                    *AUTHOR, "--demo")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(tree(root), ["data-raw/make_data.R"])

    def test_demo_templates_exist(self):
        self.assertTrue((TEMPLATES / "demo" / "small" / "analysis/explore.qmd").is_file())


if __name__ == "__main__":
    unittest.main()
