from __future__ import annotations

import unittest

from compendium_lib.sizes import (
    ADDON_MIN_SIZE, DEV_ONLY, layers_for, packages_for, required_files, size_index,
)


class SizesTest(unittest.TestCase):
    def test_layers_for(self):
        self.assertEqual(layers_for("large"), ["small", "medium", "large"])
        self.assertEqual(layers_for("small"), ["small"])

    def test_packages_cumulative(self):
        p = packages_for("large")
        self.assertEqual(
            set(p.suggests),
            {"here", "knitr", "rmarkdown", "pkgload", "testthat", "targets", "tarchetypes", "crew"},
        )
        self.assertEqual(p.imports, ())
        self.assertEqual(set(packages_for("small").suggests), {"here", "knitr", "rmarkdown"})

    def test_required_files_large_only(self):
        self.assertIn("_targets.R", required_files("large"))
        self.assertNotIn("_targets.R", required_files("medium"))
        self.assertIn("R/", required_files("medium"))
        self.assertNotIn("R/", required_files("small"))

    def test_hpc_min_size(self):
        self.assertEqual(ADDON_MIN_SIZE["hpc"], "large")

    def test_dev_only(self):
        self.assertEqual(DEV_ONLY, ("languageserver", "roxygen2"))

    def test_size_index_and_unknown(self):
        self.assertEqual(size_index("medium"), 1)
        for fn in (layers_for, packages_for, required_files, size_index):
            with self.assertRaises(ValueError):
                fn("huge")


if __name__ == "__main__":
    unittest.main()
