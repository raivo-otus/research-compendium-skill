from __future__ import annotations

import unittest

from compendium_lib.nixenv import (
    NoMarkers, add_rpkgs, env_shape, format_rpkgs_block, r_to_nix, read_rpkgs,
)

TEMPLATE = """{ system ? builtins.currentSystem }:
let
  pkgs = import (fetchTarball { url = "https://x/REV.tar.gz"; sha256 = "HASH"; }) { inherit system; };
  rpkgs = builtins.attrValues {
    inherit (pkgs.rPackages)
      # compendium:rpkgs-begin
      here
      knitr
      rmarkdown
      # compendium:rpkgs-end
      ;
  };
  devOnly = builtins.attrValues { inherit (pkgs.rPackages) languageserver roxygen2; };
  system_packages = [ pkgs.R pkgs.quarto ];
  shell = pkgs.mkShell { buildInputs = rpkgs ++ devOnly ++ system_packages; };
in
{ inherit pkgs rpkgs devOnly system_packages shell; }
"""

UNMARKED = """let
  pkgs = import <nixpkgs> {};
  a = builtins.attrValues {
    inherit (pkgs.rPackages)
      # a comment
      vegan
      here
      ;
  };
  b = builtins.attrValues { inherit (pkgs.rPackages) here knitr; };
in
pkgs.mkShell { buildInputs = a ++ b; }
"""


class NixenvTest(unittest.TestCase):
    def test_r_to_nix_dots(self):
        self.assertEqual(r_to_nix("data.table"), "data_table")

    def test_read_rpkgs_with_markers(self):
        r = read_rpkgs(TEMPLATE)
        self.assertTrue(r.marked)
        self.assertEqual(r.names, ["here", "knitr", "rmarkdown"])

    def test_read_rpkgs_fallback_without_markers(self):
        r = read_rpkgs(UNMARKED)
        self.assertFalse(r.marked)
        self.assertEqual(r.names, ["vegan", "here", "knitr"])

    def test_read_rpkgs_fallback_any_rpackages_set(self):
        # A patched set (rPackages = pkgs.rPackages.override { ... }) is
        # inherited from by its own name; an overlay's final.rPackages too.
        text = ("let rPackages = pkgs.rPackages.override { overrides = { }; };\n"
                "a = builtins.attrValues { inherit\n  (rPackages)\n  vegan here; };\n"
                "b = builtins.attrValues { inherit (final.rPackages) knitr; };\n"
                "c = builtins.attrValues { inherit (pkgs.python3Packages) numpy; };\n"
                "in a\n")
        self.assertEqual(read_rpkgs(text).names, ["vegan", "here", "knitr"])

    def test_read_rpkgs_fallback_semicolon_in_comment(self):
        text = "inherit (pkgs.rPackages)\n  # a; b\n  vegan\n  here\n  ;\n"
        self.assertEqual(read_rpkgs(text).names, ["vegan", "here"])

    def test_add_rpkgs_sorted_and_idempotent(self):
        out = add_rpkgs(TEMPLATE, ["vegan", "Biostrings", "here"])
        self.assertEqual(read_rpkgs(out).names, ["Biostrings", "here", "knitr", "rmarkdown", "vegan"])
        self.assertIn("\n      Biostrings\n", out)
        self.assertEqual(add_rpkgs(out, ["vegan", "here"]), out)
        self.assertEqual(add_rpkgs(TEMPLATE, []), TEMPLATE)

    def test_add_rpkgs_without_markers_raises(self):
        with self.assertRaises(NoMarkers):
            add_rpkgs(UNMARKED, ["x"])

    def test_format_rpkgs_block(self):
        self.assertEqual(format_rpkgs_block(["b", "A"]), "      A\n      b")

    def test_env_shape_attrset(self):
        s = env_shape(TEMPLATE)
        self.assertTrue(s.is_function)
        self.assertEqual(s.exports, {"pkgs", "rpkgs", "devOnly", "system_packages", "shell"})
        self.assertFalse(s.single_shell)

    def test_env_shape_args(self):
        self.assertEqual(env_shape(TEMPLATE).args, {"system"})
        self.assertEqual(env_shape("{ pkgs ? import <nixpkgs> { }, config ? { } }:\n"
                                   "{ shell = 1; }\n").args, {"pkgs", "config"})
        self.assertEqual(env_shape(UNMARKED).args, set())

    def test_env_shape_exports_are_top_level_names(self):
        # Both inherit and name = bindings export a name; names of a nested
        # attribute set do not.
        text = ("let pkgs = 1; shell = 2; rpkgs = 3; in\n{\n  inherit pkgs;\n"
                "  rpkgs = rpkgs; # a comment with x = 1;\n"
                "  components = { inherit devOnly system_packages; };\n"
                "  inherit (pkgs) shell;\n}\n")
        self.assertEqual(env_shape(text).exports, {"pkgs", "rpkgs", "components", "shell"})

    def test_env_shape_single_shell(self):
        s = env_shape(UNMARKED)
        self.assertFalse(s.is_function)
        self.assertTrue(s.single_shell)
        self.assertTrue(env_shape("let shell = 1; in shell\n").single_shell)


if __name__ == "__main__":
    unittest.main()
