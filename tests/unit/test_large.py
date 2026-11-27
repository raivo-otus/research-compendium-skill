from __future__ import annotations

import re
import unittest

from compendium_lib import scaffold
from compendium_lib.description import get_size, parse_pkg_list, read_dcf
from compendium_lib.grow import MANUAL_STEPS, grow, values_from_project
from compendium_lib.nixenv import r_to_nix, read_rpkgs
from compendium_lib.sizes import required_files

from .test_new import NEW_ARGS, PLACEHOLDER, SMALL_TREE, TEMPLATES, TmpDirTest, run_cli, tree

EMAIL = ["--author-email", "jane@example.org"]
MEDIUM_NEW = ["--size", "medium"] + NEW_ARGS[2:]
LARGE_NEW = ["--size", "large"] + NEW_ARGS[2:]

MEDIUM_FILES = [
    "NAMESPACE", "R/object_summary.R", "analysis/summary.qmd", "man/object_summary.Rd",
    "tests/testthat.R", "tests/testthat/test-object_summary.R",
]
LARGE_FILES = [
    "_targets.R", "_targets.yaml", "analysis/_targets.yaml", "analysis/results.qmd",
    "container.nix",
]
LARGE_TREE = sorted(SMALL_TREE + MEDIUM_FILES + LARGE_FILES)


def r_chunks(qmd: str):
    """Code lines of the ```{r} chunks of a Quarto notebook."""
    return [ln for chunk in re.findall(r"```\{r[^}]*\}\n(.*?)```", qmd, re.S)
            for ln in chunk.splitlines() if ln.strip()]


class NewLargeTest(TmpDirTest):
    """One large compendium scaffolded through the CLI."""

    def setUp(self):
        super().setUp()
        self.root = self.tmp / "proj"
        r = run_cli("new", self.root, *LARGE_NEW, *EMAIL)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_new_large_file_list(self):
        self.assertEqual(tree(self.root), LARGE_TREE)
        for rel in required_files("large"):
            p = self.root / rel.rstrip("/")
            self.assertTrue(p.is_dir() if rel.endswith("/") else p.is_file(), rel)

    def test_new_large_description_and_rpkgs(self):
        f = read_dcf(self.root / "DESCRIPTION")
        self.assertEqual(f["Config/compendium/size"], "large")
        self.assertEqual(f["Roxygen"], "list(markdown = TRUE)")
        suggests = parse_pkg_list(f["Suggests"])
        self.assertEqual(suggests, ["crew", "here", "knitr", "pkgload", "rmarkdown",
                                    "tarchetypes", "targets", "testthat"])
        self.assertEqual(read_rpkgs((self.root / "default.nix").read_text()).names,
                         [r_to_nix(p) for p in suggests])

    def test_no_placeholder_left(self):
        for p in self.root.rglob("*"):
            if p.is_file():
                self.assertIsNone(PLACEHOLDER.search(p.read_text()), p)

    def test_targets_yaml_stores(self):
        root = self.root
        self.assertIn("store: _targets", (root / "_targets.yaml").read_text())
        self.assertIn("store: ../_targets", (root / "analysis/_targets.yaml").read_text())

    def test_container_reuses_default_nix(self):
        t = (self.root / "container.nix").read_text()
        self.assertIn("import ./default.nix", t)
        self.assertNotIn("pkgs.rPackages", t)
        self.assertIn('{ system ? "x86_64-linux", tag ? "latest" }:', t)
        self.assertIn("env = import ./default.nix { inherit system; };", t)
        self.assertIn("rEnv = env.pkgs.rWrapper.override { packages = env.rpkgs; };", t)
        self.assertIn("env.system_packages", t)
        self.assertNotIn("env.devOnly", t)  # developer tools stay out of the image
        self.assertIn('name = "examplepkg";', t)

    def test_container_image_settings(self):
        t = (self.root / "container.nix").read_text()
        for s in ("dockerTools.buildLayeredImage", "inherit tag;", "bashInteractive",
                  "coreutils", "cacert", "fontconfig.bin", "dejavu_fonts", "liberation_ttf",
                  "makeFontsConf", "/etc/fonts/conf.d", "chmod 1777 tmp", "mkdir -p tmp work",
                  'WorkingDir = "/work";',
                  'Cmd = [ "${rEnv}/bin/Rscript" "-e" "targets::tar_make()" ];',
                  '"LANG=en_US.UTF-8"', '"LC_ALL=en_US.UTF-8"', '"LOCALE_ARCHIVE=',
                  '"TMPDIR=/tmp"', '"OMP_NUM_THREADS=1"',
                  '"R_LIBS_USER=/dev/null/disabled-user-library"', '"FONTCONFIG_FILE=',
                  '"XDG_CACHE_HOME=/tmp/.cache"', '"SSL_CERT_FILE=',
                  # nixpkgs' Quarto defaults to its own R, which lacks the project's packages.
                  '"QUARTO_R=${rEnv}/bin/R"',
                  # Apptainer mounts the host home: R must not read ~/.Renviron or
                  # ~/.Rprofile there (R21).
                  '"R_ENVIRON_USER=/dev/null"', '"R_PROFILE_USER=/dev/null"',
                  # rEnv wraps default.nix's R; both would claim bin/R.
                  "builtins.filter (p: p != env.pkgs.R) env.system_packages"):
            self.assertIn(s, t)

    def test_pipeline_template(self):
        t = (self.root / "_targets.R").read_text()
        for s in ("library(targets)", 'Sys.getenv("COMPENDIUM_WORKERS")',
                  "parallel::detectCores() %/% 2L",
                  "tar_option_set(controller = crew::crew_controller_local(workers = workers))",
                  "tar_source()",
                  'tar_target(data_file, "data/dataset.rds", format = "file")',
                  "tar_target(dataset, readRDS(data_file))",
                  "tar_target(dataset_summary, object_summary(dataset))"):
            self.assertIn(s, t)

    def test_results_notebook_reads_store(self):
        q = (self.root / "analysis/results.qmd").read_text()
        self.assertEqual(r_chunks(q), ["targets::tar_read(dataset_summary)"])
        self.assertNotRegex(q, r"store\s*=")
        self.assertNotIn("../_targets", q)


class GrowLargeTest(TmpDirTest):
    def new(self, name, *args):
        root = self.tmp / name
        r = run_cli("new", root, *args, *EMAIL)
        self.assertEqual(r.returncode, 0, r.stderr)
        return root

    def test_grow_medium_to_large_packages(self):
        root = self.new("proj", *MEDIUM_NEW)
        r = grow(root, "large")
        self.assertEqual(sorted(r.packages_added), ["crew", "tarchetypes", "targets"])
        self.assertTrue(r.nix_edited)
        self.assertEqual(get_size(root / "DESCRIPTION"), "large")
        self.assertEqual(sorted(p.relative_to(root).as_posix() for p in r.added), LARGE_FILES)
        self.assertEqual(r.skipped, [])
        self.assertEqual(r.manual_steps, MANUAL_STEPS["large"])

    def test_grow_small_to_large_in_one_call(self):
        root = self.new("proj", *NEW_ARGS)
        r = grow(root, "large")
        self.assertEqual(get_size(root / "DESCRIPTION"), "large")
        self.assertEqual(sorted(p.relative_to(root).as_posix() for p in r.added),
                         sorted(MEDIUM_FILES + LARGE_FILES))
        self.assertEqual(sorted(r.packages_added),
                         ["crew", "pkgload", "tarchetypes", "targets", "testthat"])
        self.assertEqual(r.manual_steps, MANUAL_STEPS["medium"] + MANUAL_STEPS["large"])
        self.assertEqual(read_dcf(root / "DESCRIPTION")["Roxygen"], "list(markdown = TRUE)")
        self.assertEqual(tree(root), LARGE_TREE)

    def test_new_large_equals_grown_small(self):
        grown = self.new("grown", *NEW_ARGS)
        grow(grown, "large")
        direct = self.new("direct", *LARGE_NEW)
        self.assertEqual(tree(grown), tree(direct))
        a, b = read_dcf(grown / "DESCRIPTION"), read_dcf(direct / "DESCRIPTION")
        for f in ("Imports", "Suggests"):
            self.assertEqual(parse_pkg_list(a.get(f, "")), parse_pkg_list(b.get(f, "")))
        for f in ("Roxygen", "Config/compendium/size"):
            self.assertEqual(a[f], b[f])
        self.assertEqual(read_rpkgs((grown / "default.nix").read_text()).names,
                         read_rpkgs((direct / "default.nix").read_text()).names)
        for rel in MEDIUM_FILES + LARGE_FILES:
            self.assertEqual((grown / rel).read_bytes(), (direct / rel).read_bytes(), rel)

    def test_image_name_is_lower_case_package(self):
        # OCI image names must be lower case; R package names need not be.
        args = list(NEW_ARGS)
        args[args.index("--name") + 1] = "Example.Pkg"
        grown = self.new("grown", *args)
        self.assertEqual(values_from_project(grown)["image_name"], "example.pkg")
        grow(grown, "large")
        self.assertIn('name = "example.pkg";', (grown / "container.nix").read_text())
        direct = self.new("direct", *(["--size", "large"] + args[2:]))
        self.assertIn('name = "example.pkg";', (direct / "container.nix").read_text())


class LargeTemplateTest(unittest.TestCase):
    def test_large_file_set(self):
        got = sorted(p.relative_to(TEMPLATES / "large").as_posix()
                     for p in (TEMPLATES / "large").rglob("*") if p.is_file())
        self.assertEqual(got, LARGE_FILES)

    def test_build_values_image_name(self):
        kw = dict(title="T", author_given="Jane", author_family="Doe", author_email=None,
                  size="large")
        self.assertEqual(scaffold.build_values(package="Example.Pkg", **kw)["image_name"],
                         "example.pkg")
        self.assertEqual(scaffold.build_values(package="ab", **kw)["image_name"], "ab")

    def test_manual_steps_large(self):
        steps = MANUAL_STEPS["large"]
        self.assertEqual(len(steps), 5)
        text = " ".join(steps)
        for s in ("R/", "_targets.R", "data_file", "targets::tar_read(", "targets::tar_make()",
                  "targets::tar_manifest()", "nix-build container.nix", "Linux builder",
                  # tar_visnetwork() needs visNetwork, which is not in the shell by default.
                  "targets::tar_visnetwork()", "visNetwork", "devOnly",
                  "references/container-and-hpc.md", "README", "Layout", "Running"):
            self.assertIn(s, text)


if __name__ == "__main__":
    unittest.main()
