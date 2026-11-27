from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from compendium_lib.description import (
    add_packages, format_pkg_field, get_size, parse_pkg_list, read_dcf, set_field,
    set_size, write_dcf,
)

DESC = """Package: demo
Title: A Demo
Authors@R: c(
    person("A", "B", role = c("aut", "cre")),
    person("C", "D", role = "ctb")
    )
Imports:
    R6,
    vegan (>= 2.6)
Suggests:
    knitr
Config/compendium/size: small
"""


class DescriptionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "DESCRIPTION"
        self.path.write_text(DESC)

    def test_parse_pkg_list_strips_versions(self):
        self.assertEqual(parse_pkg_list("R (>= 4.3), vegan (>= 2.6),\n here"), ["vegan", "here"])

    def test_add_packages_no_duplicates_across_fields(self):
        self.assertEqual(add_packages(self.path, "Suggests", ["vegan", "knitr"]), [])
        self.assertEqual(self.path.read_text(), DESC)

    def test_add_packages_adds_sorted_and_keeps_versions(self):
        added = add_packages(self.path, "Suggests", ["testthat", "here", "vegan"])
        self.assertEqual(added, ["here", "testthat"])
        f = read_dcf(self.path)
        self.assertEqual(parse_pkg_list(f["Suggests"]), ["here", "knitr", "testthat"])
        self.assertIn("vegan (>= 2.6)", f["Imports"])

    def test_add_packages_creates_field_before_size(self):
        self.path.write_text("Package: x\nConfig/compendium/size: small\n")
        self.assertEqual(add_packages(self.path, "Imports", ["b", "A"]), ["A", "b"])
        self.assertEqual(self.path.read_text(),
                         "Package: x\nImports:\n    A,\n    b\nConfig/compendium/size: small\n")

    def test_set_size_preserves_other_lines(self):
        set_size(self.path, "medium")
        old, new = DESC.splitlines(), self.path.read_text().splitlines()
        self.assertEqual(len(old), len(new))
        diff = [(a, b) for a, b in zip(old, new) if a != b]
        self.assertEqual(diff, [("Config/compendium/size: small", "Config/compendium/size: medium")])
        self.assertEqual(get_size(self.path), "medium")
        with self.assertRaises(ValueError):
            set_size(self.path, "huge")

    def test_get_size_absent(self):
        self.path.write_text("Package: x\n")
        self.assertIsNone(get_size(self.path))

    def test_set_field_appends(self):
        set_field(self.path, "License", "MIT")
        self.assertEqual(read_dcf(self.path)["License"], "MIT")

    def test_round_trip_continuation(self):
        fields = read_dcf(self.path)
        self.assertIn("\n", fields["Authors@R"])
        write_dcf(self.path, fields)
        self.assertEqual(self.path.read_text(), DESC)

    def test_format_pkg_field(self):
        self.assertEqual(format_pkg_field("Suggests", ["knitr", "here", "knitr"]),
                         "Suggests:\n    here,\n    knitr")
        self.assertEqual(format_pkg_field("Suggests", []), "")


if __name__ == "__main__":
    unittest.main()
