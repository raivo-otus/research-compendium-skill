from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path

from compendium_lib.render import (
    ConflictError, PlannedFile, UnknownPlaceholder, apply_plan, dest_name,
    merge_plans, plan_layer, render_text,
)


class RenderTextTest(unittest.TestCase):
    def test_render_replaces(self):
        self.assertEqual(render_text("Package: {{package}}", {"package": "abc"}), "Package: abc")

    def test_placeholder_name_with_digits(self):
        self.assertEqual(render_text("sha256 = \"{{nixpkgs_sha256}}\";", {"nixpkgs_sha256": "abc"}),
                         "sha256 = \"abc\";")
        self.assertEqual(render_text("A\n{{x2}}\nB\n", {"x2": ""}), "A\nB\n")

    def test_unknown_placeholder_raises(self):
        with self.assertRaises(UnknownPlaceholder) as cm:
            render_text("{{nope}}", {})
        self.assertIn("nope", str(cm.exception))

    def test_quarto_shortcode_untouched(self):
        s = "{{< include x.qmd >}}"
        self.assertEqual(render_text(s, {}), s)

    def test_nix_interpolation_untouched(self):
        s = "${pkgs.R}/bin"
        self.assertEqual(render_text(s, {}), s)

    def test_empty_placeholder_line_removed(self):
        self.assertEqual(render_text("A\n{{imports_field}}\nB\n", {"imports_field": ""}), "A\nB\n")

    def test_empty_placeholder_line_with_whitespace_removed(self):
        self.assertEqual(render_text("A\n  {{x}}  \nB", {"x": ""}), "A\nB")

    def test_inline_empty_placeholder_kept_as_empty(self):
        self.assertEqual(render_text("a {{x}} b\n", {"x": ""}), "a  b\n")

    def test_nonempty_placeholder_line_multiline_value(self):
        self.assertEqual(render_text("A\n{{x}}\nB\n", {"x": "1\n2"}), "A\n1\n2\nB\n")

    def test_dest_name(self):
        self.assertEqual(dest_name("dot-github/workflows/check.yml"), ".github/workflows/check.yml")
        self.assertEqual(dest_name("analysis/dot-gitkeep"), "analysis/.gitkeep")
        self.assertEqual(dest_name("a/b.txt"), "a/b.txt")


class PlanTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = Path(self._td.name)

    def _plan(self, names):
        return [PlannedFile(Path("src"), self.tmp / n, b"x", False) for n in names]

    def test_plan_layer(self):
        tpl = self.tmp / "tpl"
        (tpl / "dot-github").mkdir(parents=True)
        (tpl / "dot-github" / "ci.yml").write_text("n: {{package}}\n")
        (tpl / "run.sh").write_text("#!/bin/sh\n")
        (tpl / "run.sh").chmod(0o755)
        (tpl / "img.bin").write_bytes(b"\xff\xfe{{package}}")
        plan = plan_layer(tpl, self.tmp / "out", {"package": "abc"})
        by = {p.dest.relative_to(self.tmp / "out").as_posix(): p for p in plan}
        self.assertEqual(sorted(by), [".github/ci.yml", "img.bin", "run.sh"])
        self.assertEqual(by[".github/ci.yml"].content, b"n: abc\n")
        self.assertEqual(by["img.bin"].content, b"\xff\xfe{{package}}")
        self.assertTrue(by["run.sh"].executable)
        self.assertFalse(by["img.bin"].executable)

    def test_merge_plans_later_wins(self):
        a = self._plan(["f", "g"])
        b = [PlannedFile(Path("s2"), self.tmp / "f", b"new", False)]
        merged = merge_plans(a, b)
        self.assertEqual(len(merged), 2)
        self.assertEqual({m.dest.name: m.content for m in merged}["f"], b"new")

    def test_apply_plan_writes(self):
        written, skipped = apply_plan(self._plan(["d/a", "b"]))
        self.assertEqual(written, [self.tmp / "d/a", self.tmp / "b"])
        self.assertEqual(skipped, [])
        self.assertEqual((self.tmp / "d/a").read_bytes(), b"x")

    def test_apply_plan_conflict_atomic(self):
        (self.tmp / "b").write_text("old")
        with self.assertRaises(ConflictError) as cm:
            apply_plan(self._plan(["a", "b", "c"]))
        self.assertEqual(cm.exception.paths, [self.tmp / "b"])
        self.assertFalse((self.tmp / "a").exists())
        self.assertFalse((self.tmp / "c").exists())
        self.assertEqual((self.tmp / "b").read_text(), "old")

    def test_apply_plan_skip_existing(self):
        (self.tmp / "b").write_text("old")
        written, skipped = apply_plan(self._plan(["a", "b"]), skip_existing=True)
        self.assertEqual(written, [self.tmp / "a"])
        self.assertEqual(skipped, [self.tmp / "b"])
        self.assertEqual((self.tmp / "b").read_text(), "old")

    def test_apply_plan_preserves_exec_bit(self):
        plan = [PlannedFile(Path("s"), self.tmp / "run.sh", b"#!/bin/sh\n", True),
                PlannedFile(Path("s"), self.tmp / "plain", b"x", False)]
        apply_plan(plan)
        self.assertTrue(os.stat(self.tmp / "run.sh").st_mode & stat.S_IXUSR)
        self.assertFalse(os.stat(self.tmp / "plain").st_mode & stat.S_IXUSR)

    def test_apply_plan_path_with_spaces(self):
        root = self.tmp / "My Project"
        written, _ = apply_plan([PlannedFile(Path("s"), root / "sub dir" / "f.txt", b"x", False)])
        self.assertEqual(written, [root / "sub dir" / "f.txt"])
        self.assertTrue((root / "sub dir" / "f.txt").is_file())


if __name__ == "__main__":
    unittest.main()
