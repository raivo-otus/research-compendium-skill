from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from compendium_lib import gitinfo, scaffold
from compendium_lib.audit import FINDING_CODES, R_SHIPPED_PACKAGES, audit, infer_size
from compendium_lib.description import SIZE_FIELD, add_packages, get_size, read_dcf
from compendium_lib.grow import grow
from compendium_lib.nixenv import add_rpkgs
from compendium_lib.sizes import ADDON_MIN_SIZE, ADDONS, DEMO_PACKAGES, SIZES, size_index

from .test_new import TmpDirTest, run_cli

# A throwaway identity and no hooks or signing, so fixture commits never
# depend on the machine's git configuration.
GIT_ID = [
    "-c", "user.name=Audit Fixture", "-c", "user.email=audit@example.com",
    "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
    "-c", "init.defaultBranch=main",
]


def git_env():
    # GIT_DIR and friends (set when tests run inside a git hook) would point
    # the fixture commands at this repository.
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def git(root: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(root)] + GIT_ID + list(args),
                       capture_output=True, text=True, env=git_env())
    if r.returncode:
        raise AssertionError("git %s failed: %s" % (" ".join(args), r.stderr))
    return r.stdout


def commit_all(root: Path, message: str = "snapshot") -> None:
    if not (root / ".git").exists():
        git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", message)


def scaffold_into(root: Path, size: str, *, demo: bool = False, addons=()) -> Path:
    extra = DEMO_PACKAGES[size] if demo else None
    values = scaffold.build_values(
        package="auditpkg", title="An Audit Fixture", author_given="Jane",
        author_family="Doe", author_email="jane@example.org", size=size,
        extra_imports=extra.imports if extra else (),
        extra_suggests=extra.suggests if extra else (),
    )
    scaffold.new_compendium(root, size=size, values=values, addons=addons, demo=demo)
    return root


def add_local_data(root: Path) -> None:
    """Files a user has on disk that git must ignore: data, raw data and the
    hpc site profile."""
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "dataset.rds").write_bytes(b"\x1f\x8bnot-really-rds")
    (root / "data-raw" / "counts.csv").write_text("a,b\n1,2\n")
    (root / "data-raw" / "batch2").mkdir()
    (root / "data-raw" / "batch2" / "more.csv.gz").write_bytes(b"\x1f\x8b")
    if (root / "hpc").is_dir():
        (root / "hpc" / "site.env").write_text('SITE_ACCOUNT="project_0"\n')


def codes(report):
    return [f.code for f in report.findings]


def describe(report):
    return "\n".join("%s %s %s: %s" % (f.severity, f.code, f.path, f.message)
                     for f in report.findings)


def snapshot(root: Path):
    """Every file under root (.git included): mtime, size and content hash."""
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.is_symlink():
            st = p.stat()
            out[p.relative_to(root).as_posix()] = (
                st.st_mtime_ns, st.st_size, hashlib.sha256(p.read_bytes()).hexdigest())
    return out


def remove_line(path: Path, pattern: str) -> None:
    lines = path.read_text().splitlines(keepends=True)
    kept = [ln for ln in lines if not re.search(pattern, ln)]
    assert len(kept) < len(lines), "no line matched %r in %s" % (pattern, path)
    path.write_text("".join(kept))


class AuditTest(TmpDirTest):
    def make(self, size="small", *, name=None, git_repo=True, data=True, **kw) -> Path:
        root = self.tmp / (name or size)
        scaffold_into(root, size, **kw)
        if data:
            add_local_data(root)
        if git_repo:
            commit_all(root, "Scaffold compendium")
        return root

    def assertHas(self, report, code, path=None, count=None):
        found = [f for f in report.findings if f.code == code
                 and (path is None or f.path == path)]
        self.assertTrue(found, "no %s%s finding in:\n%s"
                        % (code, "" if path is None else " for " + path, describe(report)))
        if count is not None:
            self.assertEqual(len(found), count, describe(report))
        for f in found:
            self.assertEqual(f.severity, FINDING_CODES[code])
            self.assertTrue(f.message and f.fix, f)
        return found

    def assertLacks(self, report, code, path=None):
        found = [f for f in report.findings if f.code == code
                 and (path is None or f.path == path)]
        self.assertEqual(found, [], describe(report))

    def assertOnlyInfo(self, report, label=""):
        bad = [f for f in report.findings if f.severity != "info"]
        self.assertEqual(bad, [], "%s:\n%s" % (label, describe(report)))


class FindingCodesTest(unittest.TestCase):
    def test_codes_and_severities(self):
        self.assertEqual(FINDING_CODES, {
            "NOT_GIT": "info",
            "SIZE_UNDECLARED": "info",
            "SIZE_MISSING_FILES": "error",
            "SIZE_EXTRA": "warning",
            "DATA_TRACKED": "error",
            "DATA_IN_HISTORY": "error",
            "DATA_RAW_SCRIPT_UNTRACKED": "warning",
            "GITIGNORE_DATA": "error",
            "SITE_ENV_TRACKED": "error",
            "ENV_NO_DEFAULT_NIX": "error",
            "ENV_DEFAULT_SHAPE": "error",
            "ENV_NO_SHELL_NIX": "error",
            "ENV_SHELL_NIX_SELECT": "error",
            "ENV_SINGLE_SHELL": "warning",
            "ENV_RENV": "warning",
            "ENV_FLAKE_ONLY": "warning",
            "PKG_MISSING_IN_NIX": "error",
            "PKG_MISSING_IN_DESCRIPTION": "warning",
            "PKG_INSTALL_CALLS": "warning",
            "CONTAINER_MISSING": "error",
            "CONTAINER_OWN_PKGS": "error",
            "CONTAINER_DATA": "error",
            "STORE_YAML_MISSING": "error",
            "STORE_YAML_MISMATCH": "error",
            "NOTEBOOK_STORE_PATH": "warning",
            "HPC_WITHOUT_LARGE": "error",
        })

    def test_every_code_has_a_test(self):
        src = Path(__file__).read_text()
        # The first string argument of every assertHas(...) call.
        asserted = set(re.findall(r'assertHas\([^"]*"([A-Z_]+)"', src))
        self.assertEqual(asserted, set(FINDING_CODES))

    def test_shipped_packages_constant(self):
        for name in ("stats", "utils", "methods", "tools", "grDevices", "graphics",
                     "parallel", "grid", "splines", "stats4", "tcltk", "compiler", "base",
                     "datasets", "Matrix", "MASS", "lattice", "nlme", "survival", "mgcv",
                     "cluster", "boot", "class", "codetools", "foreign", "KernSmooth",
                     "nnet", "rpart", "spatial"):
            self.assertIn(name, R_SHIPPED_PACKAGES)
        self.assertNotIn("vegan", R_SHIPPED_PACKAGES)


class CleanScaffoldTest(AuditTest):
    """R28: what users audit first must come out clean."""

    def cases(self):
        for size in SIZES:
            allowed = tuple(a for a in ADDONS
                            if size_index(size) >= size_index(ADDON_MIN_SIZE.get(a, "small")))
            yield size, {}
            yield size + "-demo", {"demo": True}
            for addon in allowed:
                yield "%s-%s" % (size, addon), {"addons": (addon,)}
            yield size + "-all", {"addons": allowed}
            yield size + "-demo-all", {"demo": True, "addons": allowed}

    def test_clean_scaffolds_have_no_errors_or_warnings(self):
        seen = set()
        for label, kw in self.cases():
            with self.subTest(label):
                size = label.split("-")[0]
                root = self.make(size, name=label, **kw)
                report = audit(root)
                self.assertEqual((report.size, report.size_source), (size, "declared"))
                self.assertOnlyInfo(report, label)
                seen.update(kw.get("addons", ()))
        self.assertEqual(seen, set(ADDONS))

    def test_grown_small_to_large_is_clean(self):
        root = self.tmp / "grown"
        scaffold_into(root, "small")
        add_local_data(root)
        commit_all(root, "small")
        grow(root, "medium")
        commit_all(root, "medium")
        self.assertOnlyInfo(audit(root), "grown to medium")
        grow(root, "large")
        commit_all(root, "large")
        report = audit(root)
        self.assertEqual((report.size, report.size_source), ("large", "declared"))
        self.assertOnlyInfo(report, "grown to large")

    def test_clean_git_scaffold_has_no_findings_at_all(self):
        self.assertEqual(audit(self.make("large", addons=("hpc",))).findings, [])

    def test_paths_are_relative(self):
        root = self.make("large", git_repo=False)
        (root / "container.nix").unlink()
        (root / "shell.nix").unlink()
        for f in audit(root).findings:
            if f.path is not None:
                self.assertFalse(Path(f.path).is_absolute(), f)
                self.assertNotIn(str(self.tmp), f.path + f.message + f.fix)


class SizeTest(AuditTest):
    def test_inferred_size(self):
        root = self.make("large")
        remove_line(root / "DESCRIPTION", r"^Config/compendium/size:")
        report = audit(root)
        self.assertEqual((report.size, report.size_source), ("large", "inferred"))
        [f] = self.assertHas(report, "SIZE_UNDECLARED", count=1)
        self.assertIn("large", f.message)
        self.assertIn("adopt", f.fix)
        self.assertOnlyInfo(report)

    def test_infer_size_rules(self):
        root = self.tmp / "p"
        root.mkdir()
        self.assertEqual(infer_size(root), "small")
        (root / "R").mkdir()
        self.assertEqual(infer_size(root), "small")  # an empty R/ is not code
        (root / "R" / "f.R").write_text("f <- function() 1\n")
        self.assertEqual(infer_size(root), "medium")
        (root / "_targets.R").write_text("list()\n")
        self.assertEqual(infer_size(root), "large")

    def test_unknown_declared_size_is_inferred(self):
        root = self.make("medium", git_repo=False)
        text = (root / "DESCRIPTION").read_text().replace(
            "Config/compendium/size: medium", "Config/compendium/size: huge")
        (root / "DESCRIPTION").write_text(text)
        report = audit(root)
        self.assertEqual((report.size, report.size_source), ("medium", "inferred"))
        [f] = self.assertHas(report, "SIZE_UNDECLARED", count=1)
        self.assertIn("huge", f.message)

    def test_size_missing_files(self):
        root = self.make("medium")
        (root / "data-raw" / "make_data.R").unlink()
        (root / "tests" / "testthat.R").unlink()
        for p in sorted((root / "analysis").iterdir()):
            p.unlink()
        (root / "analysis").rmdir()
        report = audit(root)
        for path in ("data-raw/make_data.R", "tests/testthat.R", "analysis/"):
            self.assertHas(report, "SIZE_MISSING_FILES", path=path, count=1)

    def test_equivalent_layout_files_count(self):
        root = self.make("small")
        (root / "README.md").rename(root / "README.MD")
        (root / "LICENSE").unlink()
        (root / "LICENSE.md").rename(root / "LICENCE.md")
        (root / "data-raw" / "make_data.R").rename(root / "data-raw" / "build_dataset.R")
        (root / "data-raw" / "make_synthetic.R").rename(
            root / "data-raw" / "simulate_counts.R")
        self.assertLacks(audit(root), "SIZE_MISSING_FILES")

    def test_data_raw_scripts_by_role(self):
        root = self.make("small")
        (root / "data-raw" / "make_synthetic.R").unlink()
        [f] = self.assertHas(audit(root), "SIZE_MISSING_FILES", count=1)
        self.assertEqual(f.path, "data-raw/make_synthetic.R")
        self.assertIn("synthetic", f.message)
        (root / "data-raw" / "make_data.R").unlink()
        report = audit(root)
        self.assertHas(report, "SIZE_MISSING_FILES", path="data-raw/make_data.R", count=1)
        self.assertHas(report, "SIZE_MISSING_FILES", path="data-raw/make_synthetic.R",
                       count=1)
        # "sample" names biological samples as often as a sample dataset, so
        # it does not make a script the synthetic one.
        (root / "data-raw" / "sample_info.R").write_text("x <- 1\n")
        report = audit(root)
        self.assertLacks(report, "SIZE_MISSING_FILES", path="data-raw/make_data.R")
        self.assertHas(report, "SIZE_MISSING_FILES", path="data-raw/make_synthetic.R")

    def test_missing_files_with_their_own_code_are_reported_once(self):
        root = self.make("large")
        for rel in ("default.nix", "shell.nix", "container.nix", "_targets.yaml"):
            (root / rel).unlink()
        report = audit(root)
        self.assertLacks(report, "SIZE_MISSING_FILES")
        self.assertHas(report, "ENV_NO_DEFAULT_NIX")
        self.assertHas(report, "ENV_NO_SHELL_NIX")
        self.assertHas(report, "CONTAINER_MISSING")
        self.assertHas(report, "STORE_YAML_MISSING", path="_targets.yaml")

    def test_missing_description(self):
        root = self.make("small", git_repo=False)
        (root / "DESCRIPTION").unlink()
        report = audit(root)
        self.assertEqual((report.size, report.size_source), ("small", "inferred"))
        self.assertHas(report, "SIZE_MISSING_FILES", path="DESCRIPTION")
        self.assertHas(report, "SIZE_UNDECLARED")

    def test_size_extra(self):
        root = self.make("small")
        (root / "_targets.R").write_text("list()\n")
        (root / "R").mkdir()
        report = audit(root)
        self.assertHas(report, "SIZE_EXTRA", path="_targets.R", count=1)
        self.assertHas(report, "SIZE_EXTRA", path="R/", count=1)
        self.assertEqual(report.size, "small")

    def test_hpc_without_large(self):
        root = self.make("medium")
        (root / "hpc").mkdir()
        (root / "hpc" / "submit.sh").write_text("#!/bin/bash\n")
        report = audit(root)
        self.assertHas(report, "HPC_WITHOUT_LARGE", path="hpc/", count=1)

    def test_hpc_at_large_is_fine(self):
        self.assertLacks(audit(self.make("large", addons=("hpc",))), "HPC_WITHOUT_LARGE")


class DataTest(AuditTest):
    def test_data_tracked_any_extension(self):
        root = self.make("small")
        (root / "data-raw" / "sub").mkdir()
        (root / "data-raw" / "sub" / "x.csv.gz").write_bytes(b"\x1f\x8b")
        (root / "data-raw" / "MANIFEST.sha256").write_text("0  counts.csv\n")
        git(root, "add", "-f", "data-raw/sub/x.csv.gz", "data/dataset.rds",
            "data-raw/MANIFEST.sha256")
        report = audit(root)
        self.assertHas(report, "DATA_TRACKED", path="data-raw/sub/x.csv.gz", count=1)
        self.assertHas(report, "DATA_TRACKED", path="data/dataset.rds", count=1)
        # Scripts, the README and the manifest are what belongs in git.
        for allowed in ("data-raw/make_data.R", "data-raw/README.md",
                        "data-raw/MANIFEST.sha256"):
            self.assertLacks(report, "DATA_TRACKED", path=allowed)

    def test_many_tracked_files_are_capped(self):
        root = self.make("small")
        for i in range(60):
            (root / "data" / ("part%02d.csv" % i)).write_text("x\n")
        git(root, "add", "-f", "data")
        found = self.assertHas(audit(root), "DATA_TRACKED")
        self.assertLess(len(found), 40)
        self.assertIn("more", found[-1].message)

    def test_data_in_history(self):
        root = self.make("small")
        git(root, "add", "-f", "data/dataset.rds")
        git(root, "commit", "-q", "-m", "add data")
        git(root, "rm", "-q", "--cached", "data/dataset.rds")
        git(root, "commit", "-q", "-m", "untrack data")
        report = audit(root)
        self.assertLacks(report, "DATA_TRACKED")
        [f] = self.assertHas(report, "DATA_IN_HISTORY", path="data/dataset.rds", count=1)
        self.assertIn("history", f.fix)

    def test_data_in_history_on_another_branch(self):
        root = self.make("small")
        git(root, "checkout", "-q", "-b", "side")
        git(root, "add", "-f", "data-raw/counts.csv")
        git(root, "commit", "-q", "-m", "raw data on a branch")
        git(root, "checkout", "-q", "main")
        self.assertHas(audit(root), "DATA_IN_HISTORY", path="data-raw/counts.csv")

    def test_tracked_data_is_not_also_reported_as_history(self):
        root = self.make("small")
        git(root, "add", "-f", "data/dataset.rds")
        git(root, "commit", "-q", "-m", "add data")
        report = audit(root)
        self.assertHas(report, "DATA_TRACKED", path="data/dataset.rds")
        self.assertLacks(report, "DATA_IN_HISTORY")

    def test_gitignore_data(self):
        root = self.make("small")
        (root / ".gitignore").write_text("/_targets/\n.Rhistory\n")
        report = audit(root)
        self.assertHas(report, "GITIGNORE_DATA", count=2)
        self.assertEqual({f.path for f in report.findings if f.code == "GITIGNORE_DATA"},
                         {".gitignore"})

    def test_gitignore_data_outside_git(self):
        root = self.make("small", git_repo=False)
        self.assertLacks(audit(root), "GITIGNORE_DATA")
        remove_line(root / ".gitignore", r"^/data/$")
        report = audit(root)
        [f] = self.assertHas(report, "GITIGNORE_DATA", count=1)
        self.assertIn("data/", f.message)
        remove_line(root / ".gitignore", r"^/data-raw/\*$")
        self.assertHas(audit(root), "GITIGNORE_DATA", count=2)

    def test_gitignore_rules_in_data_folder_count_outside_git(self):
        root = self.make("small", git_repo=False)
        (root / ".gitignore").write_text("/data-raw/*\n!/data-raw/*.R\n")
        (root / "data" / ".gitignore").write_text("*\n!.gitignore\n")
        self.assertLacks(audit(root), "GITIGNORE_DATA")

    def test_gitignore_negation_outside_git(self):
        root = self.make("small", git_repo=False)
        with (root / ".gitignore").open("a") as fh:
            fh.write("!/data-raw/*.csv\n")
        [f] = self.assertHas(audit(root), "GITIGNORE_DATA", count=1)
        self.assertIn("data-raw/", f.message)

    def test_global_excludes_do_not_count(self):
        # Only the project's own rules protect collaborators' clones.
        root = self.make("small")
        (root / ".gitignore").write_text("/_targets/\n")
        home = self.tmp / "home"
        (home / ".config" / "git").mkdir(parents=True)
        # git's default global excludes file, used when no config names one.
        (home / ".config" / "git" / "ignore").write_text("data/\ndata-raw/\n")
        env = {"HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")}
        with mock.patch.dict(os.environ, env):
            self.assertTrue(subprocess.run(
                ["git", "-C", str(root), "check-ignore", "-q", "data/x.rds"],
                env=git_env()).returncode == 0, "fixture: global excludes not in effect")
            self.assertHas(audit(root), "GITIGNORE_DATA", count=2)

    def test_data_raw_script_untracked(self):
        root = self.make("small")
        (root / "data-raw" / "clean_batch2.R").write_text("x <- 1\n")
        report = audit(root)
        [f] = self.assertHas(report, "DATA_RAW_SCRIPT_UNTRACKED",
                             path="data-raw/clean_batch2.R", count=1)
        self.assertIn("only record", f.message)
        self.assertIn("git add", f.fix)

    def test_data_raw_scripts_ignored_with_the_data(self):
        root = self.make("small", git_repo=False)
        (root / ".gitignore").write_text("/data/\n/data-raw/\n")
        commit_all(root)
        report = audit(root)
        self.assertLacks(report, "GITIGNORE_DATA")
        found = self.assertHas(report, "DATA_RAW_SCRIPT_UNTRACKED", count=2)
        self.assertEqual({f.path for f in found},
                         {"data-raw/make_data.R", "data-raw/make_synthetic.R"})
        self.assertTrue(all("!/data-raw/*.R" in f.fix for f in found))

    def test_first_commit_tracks_data_raw_scripts(self):
        # A normal first commit (git add -A) tracks the scripts.
        self.assertLacks(audit(self.make("small", demo=True)), "DATA_RAW_SCRIPT_UNTRACKED")

    def test_data_raw_scripts_before_the_first_commit(self):
        # Until the project tracks DESCRIPTION, nothing is tracked yet by design.
        root = self.make("small", git_repo=False)
        git(root, "init", "-q")
        report = audit(root)
        self.assertLacks(report, "DATA_RAW_SCRIPT_UNTRACKED")
        self.assertOnlyInfo(report)
        self.assertLacks(audit(self.make("small", name="plain", git_repo=False)),
                         "DATA_RAW_SCRIPT_UNTRACKED")

    def test_site_env_tracked(self):
        root = self.make("large", addons=("hpc",))
        git(root, "add", "-f", "hpc/site.env")
        [f] = self.assertHas(audit(root), "SITE_ENV_TRACKED", path="hpc/site.env", count=1)
        self.assertIn("git rm --cached", f.fix)


class GitTest(AuditTest):
    def test_audit_not_git(self):
        root = self.make("small", git_repo=False)
        (root / "shell.nix").unlink()
        report = audit(root)
        self.assertHas(report, "NOT_GIT", count=1)
        self.assertHas(report, "ENV_NO_SHELL_NIX")

    def test_git_missing_is_reported_not_raised(self):
        root = self.make("small")
        empty = self.tmp / "empty-bin"
        empty.mkdir()
        with mock.patch.dict(os.environ, {"PATH": str(empty)}):
            report = audit(root)
        [f] = self.assertHas(report, "NOT_GIT", count=1)
        self.assertIn("git", f.message)
        self.assertIn("not found", f.message)

    def test_git_failure_is_reported_not_raised(self):
        root = self.make("small")
        with mock.patch.object(gitinfo, "files_in_history",
                               side_effect=gitinfo.GitError("git log failed: boom")):
            report = audit(root)
        [f] = self.assertHas(report, "NOT_GIT", count=1)
        self.assertIn("boom", f.message)
        self.assertLacks(report, "GITIGNORE_DATA")  # falls back to reading .gitignore
        # git's own messages name the repository; a finding never does.
        err = gitinfo.GitError("git log failed: fatal: unsafe repository '%s'" % root.resolve())
        with mock.patch.object(gitinfo, "files_in_history", side_effect=err):
            [f] = self.assertHas(audit(root), "NOT_GIT", count=1)
        self.assertNotIn(str(self.tmp.resolve()), f.message)
        self.assertNotIn(str(self.tmp), f.message)

    def test_compendium_in_a_subfolder_of_a_repo(self):
        outer = self.tmp / "outer"
        outer.mkdir()
        root = outer / "project"
        scaffold_into(root, "small")
        add_local_data(root)
        commit_all(outer)
        git(outer, "add", "-f", "project/data/dataset.rds")
        report = audit(root)
        self.assertLacks(report, "NOT_GIT")
        self.assertHas(report, "DATA_TRACKED", path="data/dataset.rds")
        self.assertEqual(gitinfo.tracked_files(root, ["data"]), ["data/dataset.rds"])
        git(outer, "commit", "-q", "-m", "data")
        git(outer, "rm", "-q", "--cached", "project/data/dataset.rds")
        self.assertEqual(gitinfo.files_in_history(root, ["data"]), ["data/dataset.rds"])

    def test_gitinfo_basics(self):
        root = self.make("small")
        self.assertTrue(gitinfo.is_git_repo(root))
        plain = self.tmp / "plain"
        plain.mkdir()
        self.assertFalse(gitinfo.is_git_repo(plain))
        self.assertTrue(gitinfo.is_ignored(root, "data/x.rds"))
        self.assertFalse(gitinfo.is_ignored(root, "data-raw/make_data.R"))
        self.assertEqual(gitinfo.files_in_history(root, ["data"]), [])
        self.assertIn("data-raw/make_data.R", gitinfo.tracked_files(root, ["data-raw"]))

    def test_empty_repo(self):
        root = self.make("small", git_repo=False)
        git(root, "init", "-q")
        report = audit(root)
        self.assertLacks(report, "NOT_GIT")
        self.assertOnlyInfo(report)

    def test_audit_is_read_only(self):
        """R30: auditing never writes to a project, git's index included."""
        root = self.make("large", addons=("hpc",))
        git(root, "add", "-f", "data/dataset.rds")  # so the data checks have work to do
        # A tracked file whose mtime no longer matches the index: a command
        # that refreshes the index (git status) would rewrite .git/index.
        readme = root / "README.md"
        st = readme.stat()
        os.utime(readme, ns=(st.st_atime_ns, st.st_mtime_ns + 5 * 10**9))
        index = root / ".git" / "index"
        before = (index.stat().st_mtime_ns, index.read_bytes())
        tree = snapshot(root)
        audit(root)
        r = run_cli("audit", root, "--json")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertEqual((index.stat().st_mtime_ns, index.read_bytes()), before)
        self.assertEqual(snapshot(root), tree)
        # Control: the fixture does notice an index refresh.
        subprocess.run(["git", "-C", str(root), "status", "--porcelain"],
                       capture_output=True, env=git_env())
        self.assertNotEqual((index.stat().st_mtime_ns, index.read_bytes()), before)


class EnvTest(AuditTest):
    def test_env_no_default_nix(self):
        root = self.make("small")
        (root / "default.nix").unlink()
        report = audit(root)
        self.assertHas(report, "ENV_NO_DEFAULT_NIX", path="default.nix", count=1)
        self.assertLacks(report, "ENV_DEFAULT_SHAPE")
        self.assertLacks(report, "PKG_MISSING_IN_NIX")

    def test_env_no_shell_nix(self):
        root = self.make("small")
        (root / "shell.nix").unlink()
        self.assertHas(audit(root), "ENV_NO_SHELL_NIX", path="shell.nix", count=1)

    def test_env_shell_nix_select(self):
        root = self.make("small")
        (root / "shell.nix").write_text("# .shell is what we want\nimport ./default.nix { }\n")
        self.assertHas(audit(root), "ENV_SHELL_NIX_SELECT", path="shell.nix", count=1)
        (root / "shell.nix").write_text("let env = import ./default.nix { };\nin env.shell\n")
        self.assertLacks(audit(root), "ENV_SHELL_NIX_SELECT")

    def test_env_single_shell(self):
        root = self.make("small")
        (root / "default.nix").write_text(
            "let\n  pkgs = import <nixpkgs> { };\n"
            "  rpkgs = builtins.attrValues {\n"
            "    inherit (pkgs.rPackages) here knitr rmarkdown;\n  };\n"
            "in\npkgs.mkShell { buildInputs = rpkgs ++ [ pkgs.R ]; }\n")
        report = audit(root)
        # One root cause, one finding: the single shell, not also its shape.
        [f] = self.assertHas(report, "ENV_SINGLE_SHELL", path="default.nix", count=1)
        self.assertLacks(report, "ENV_DEFAULT_SHAPE")
        self.assertIn("{ system ? builtins.currentSystem }:", f.fix)
        # The package list of such a file is still read.
        self.assertLacks(report, "PKG_MISSING_IN_NIX")
        self.assertLacks(report, "PKG_MISSING_IN_DESCRIPTION")

    def test_env_renv(self):
        root = self.make("small")
        (root / "renv.lock").write_text("{}\n")
        (root / "renv").mkdir()
        (root / "renv" / "activate.R").write_text("# renv\n")
        [f] = self.assertHas(audit(root), "ENV_RENV", count=1)
        self.assertIn("renv.lock", f.message)

    def test_env_renv_from_rprofile(self):
        root = self.make("small")
        (root / ".Rprofile").write_text('source("renv/activate.R")\n')
        self.assertHas(audit(root), "ENV_RENV", path=".Rprofile")

    def test_env_flake_only(self):
        root = self.make("small")
        (root / "default.nix").unlink()
        (root / "shell.nix").unlink()
        (root / "flake.nix").write_text("{ outputs = { self }: { }; }\n")
        report = audit(root)
        self.assertHas(report, "ENV_FLAKE_ONLY", path="flake.nix", count=1)
        # The flake is the root cause; ENV_FLAKE_ONLY says what to do about it.
        self.assertLacks(report, "ENV_NO_DEFAULT_NIX")
        self.assertLacks(report, "ENV_DEFAULT_SHAPE")

    def test_env_flake_wrapper_default_nix(self):
        root = self.make("small")
        (root / "flake.nix").write_text("{ outputs = { self }: { }; }\n")
        (root / "default.nix").write_text(
            "(import (fetchTarball \"https://example.org/flake-compat.tar.gz\") "
            "{ src = ./.; }).defaultNix\n")
        report = audit(root)
        [f] = self.assertHas(report, "ENV_FLAKE_ONLY", path="flake.nix", count=1)
        self.assertIn("default.nix", f.message)
        for code in ("ENV_SINGLE_SHELL", "ENV_DEFAULT_SHAPE", "ENV_NO_DEFAULT_NIX"):
            self.assertLacks(report, code)

    def test_env_default_shape(self):
        root = self.make("small")
        nix = root / "default.nix"
        base = nix.read_text()
        header = "{ system ? builtins.currentSystem }:\n"
        exports = "inherit pkgs rpkgs devOnly system_packages shell;"
        cases = {
            "not a function": base.replace(header, ""),
            "no system argument": base.replace(header, "{ pkgs ? import <nixpkgs> { } }:\n"),
            "devOnly": base.replace(exports, "inherit pkgs rpkgs system_packages shell;"),
        }
        for label, text in cases.items():
            with self.subTest(label):
                nix.write_text(text)
                report = audit(root)
                [f] = self.assertHas(report, "ENV_DEFAULT_SHAPE", path="default.nix", count=1)
                self.assertIn(label.split()[-1] if label != "devOnly" else "devOnly",
                              f.message)
                self.assertIn("shell.nix", f.message)
                self.assertLacks(report, "ENV_SINGLE_SHELL")
        # Every problem of one file in one finding.
        nix.write_text(base.replace(header, "").replace(exports, "inherit pkgs shell;"))
        [f] = self.assertHas(audit(root), "ENV_DEFAULT_SHAPE", count=1)
        for word in ("function", "rpkgs", "devOnly", "system_packages"):
            self.assertIn(word, f.message)

    def test_env_default_shape_accepts_bindings(self):
        root = self.make("small")
        nix = root / "default.nix"
        nix.write_text(nix.read_text().replace(
            "inherit pkgs rpkgs devOnly system_packages shell;",
            "inherit pkgs rpkgs devOnly;\n  system_packages = system_packages;\n"
            "  shell = shell;"))
        self.assertLacks(audit(root), "ENV_DEFAULT_SHAPE")

    def test_flake_next_to_default_nix_is_fine(self):
        root = self.make("small")
        (root / "flake.nix").write_text("{ outputs = { self }: { }; }\n")
        self.assertLacks(audit(root), "ENV_FLAKE_ONLY")


class PackageTest(AuditTest):
    def test_pkg_missing_in_nix_dotted(self):
        root = self.make("small")
        add_packages(root / "DESCRIPTION", "Suggests", ["data.table"])
        [f] = self.assertHas(audit(root), "PKG_MISSING_IN_NIX", path="default.nix", count=1)
        self.assertIn("data_table", f.message)
        self.assertIn("data.table", f.message)
        nix = root / "default.nix"
        nix.write_text(add_rpkgs(nix.read_text(), ["data_table"]))
        self.assertLacks(audit(root), "PKG_MISSING_IN_NIX")

    def test_depends_and_imports_are_read(self):
        root = self.make("small")
        text = (root / "DESCRIPTION").read_text().replace(
            "License:", "Depends:\n    R (>= 4.1),\n    vegan (>= 2.6)\nImports: ape\nLicense:")
        (root / "DESCRIPTION").write_text(text)
        report = audit(root)
        missing = {f.message for f in report.findings if f.code == "PKG_MISSING_IN_NIX"}
        self.assertEqual(len(missing), 2, describe(report))
        self.assertTrue(any("vegan" in m for m in missing))
        self.assertTrue(any("ape" in m for m in missing))

    def test_packages_shipped_with_r_are_not_required(self):
        root = self.make("small")
        text = (root / "DESCRIPTION").read_text().replace(
            "License:", "Depends: R (>= 4.1), methods\nImports: stats, utils, Matrix, "
            "survival\nLicense:")
        (root / "DESCRIPTION").write_text(text)
        self.assertLacks(audit(root), "PKG_MISSING_IN_NIX")

    def test_pkg_missing_in_description(self):
        root = self.make("small")
        nix = root / "default.nix"
        nix.write_text(add_rpkgs(nix.read_text(), ["data_table", "vegan"]))
        report = audit(root)
        found = self.assertHas(report, "PKG_MISSING_IN_DESCRIPTION", path="DESCRIPTION", count=2)
        self.assertTrue(any("data_table" in f.message for f in found))

    def test_markerless_default_nix_still_parsed(self):
        root = self.make("small")
        nix = root / "default.nix"
        remove_line(nix, r"# compendium:rpkgs-(begin|end)")
        # The fallback unions every inherit (pkgs.rPackages) block, devOnly's
        # too: languageserver and roxygen2 must not count as undeclared.
        report = audit(root)
        self.assertLacks(report, "PKG_MISSING_IN_DESCRIPTION")
        self.assertLacks(report, "PKG_MISSING_IN_NIX")
        add_packages(root / "DESCRIPTION", "Imports", ["ggplot2"])
        [f] = self.assertHas(audit(root), "PKG_MISSING_IN_NIX", count=1)
        self.assertIn("ggplot2", f.message)

    def write_markerless(self, root, body):
        """A markerless default.nix of the compendium shape with ``body`` as
        its let bindings."""
        (root / "default.nix").write_text(
            "{ system ? builtins.currentSystem }:\nlet\n"
            "  pkgs = import <nixpkgs> { inherit system; };\n%s"
            "  devOnly = builtins.attrValues { inherit (pkgs.rPackages) languageserver; };\n"
            "  system_packages = [ pkgs.R ];\n"
            "  shell = pkgs.mkShell { buildInputs = rpkgs ++ devOnly; };\n"
            "in\n{ inherit pkgs rpkgs devOnly system_packages shell; }\n" % body)

    def test_rpkgs_binding_only_without_markers(self):
        # Inputs of a package built in default.nix are not the project's own.
        root = self.make("small")
        self.write_markerless(root, (
            "  helper = pkgs.rPackages.buildRPackage {\n"
            "    name = \"helper\";\n"
            "    propagatedBuildInputs = builtins.attrValues {\n"
            "      inherit (pkgs.rPackages) jsonlite R6;\n    };\n  };\n"
            "  rpkgs = builtins.attrValues {\n"
            "    inherit (pkgs.rPackages) here knitr rmarkdown; # a ; comment\n  };\n"))
        report = audit(root)
        self.assertLacks(report, "PKG_MISSING_IN_DESCRIPTION")
        self.assertLacks(report, "PKG_MISSING_IN_NIX")

    def test_rpkgs_from_a_patched_set_and_bare_inherit(self):
        root = self.make("small")
        add_packages(root / "DESCRIPTION", "Imports", ["patchedpkg"])
        self.write_markerless(root, (
            "  rPackages = pkgs.rPackages.override { overrides = { }; };\n"
            "  patchedpkg = rPackages.patchedpkg.overrideAttrs (old: { });\n"
            "  rpkgs = builtins.attrValues {\n"
            "    inherit\n      (rPackages)\n      here\n      knitr\n      rmarkdown\n      ;\n"
            "    inherit patchedpkg;\n  };\n"))
        report = audit(root)
        self.assertLacks(report, "PKG_MISSING_IN_NIX")
        self.assertLacks(report, "PKG_MISSING_IN_DESCRIPTION")
        # The binding is still what counts: a name only it lacks is missing.
        add_packages(root / "DESCRIPTION", "Imports", ["vegan"])
        [f] = self.assertHas(audit(root), "PKG_MISSING_IN_NIX", count=1)
        self.assertIn("vegan", f.message)

    def test_rpkgs_with_list_form(self):
        root = self.make("small")
        self.write_markerless(root, (
            "  rpkgs = with pkgs.rPackages; [\n    here knitr # notebooks\n    rmarkdown\n  ];\n"))
        report = audit(root)
        self.assertLacks(report, "PKG_MISSING_IN_NIX")
        self.assertLacks(report, "PKG_MISSING_IN_DESCRIPTION")

    def test_pkg_missing_in_nix_fix_names_override(self):
        root = self.make("small")
        add_packages(root / "DESCRIPTION", "Imports", ["localpkg"])
        [f] = self.assertHas(audit(root), "PKG_MISSING_IN_NIX", count=1)
        self.assertIn("rPackages.override", f.fix)
        # The shell may still have it through another package; rpkgs must list it.
        self.assertNotIn("lacks", f.message)

    def test_pkg_install_calls(self):
        root = self.make("medium")
        (root / "R" / "setup.R").write_text(
            "# never call install.packages() in a compendium\n"
            "ensure <- function() renv::restore()\n")
        nb = root / "analysis" / "summary.qmd"
        nb.write_text(nb.read_text() + "\n```{r}\ninstall.packages(\"vegan\")\n```\n")
        (root / "_targets.R").write_text("remotes::install_github('a/b')\n")
        report = audit(root)
        self.assertHas(report, "PKG_INSTALL_CALLS", path="R/setup.R", count=1)
        self.assertHas(report, "PKG_INSTALL_CALLS", path="analysis/summary.qmd", count=1)
        self.assertHas(report, "PKG_INSTALL_CALLS", path="_targets.R", count=1)

    def test_install_calls_in_comments_and_prose_are_ignored(self):
        root = self.make("small")
        (root / "data-raw" / "make_data.R").write_text(
            "# Do not use install.packages() or renv:: here.\n"
            "x <- \"text with # install.packages( inside\"\n")
        nb = root / "analysis" / "explore.qmd"
        nb.write_text(nb.read_text() + "\nNever run `install.packages()` or `pak::pak()`.\n"
                      "\n```{r}\n# install.packages('x')\n1 + 1\n```\n")
        self.assertLacks(audit(root), "PKG_INSTALL_CALLS")


class ContainerTest(AuditTest):
    def test_container_missing(self):
        root = self.make("large")
        (root / "container.nix").unlink()
        report = audit(root)
        self.assertHas(report, "CONTAINER_MISSING", path="container.nix", count=1)
        self.assertLacks(report, "SIZE_MISSING_FILES")

    def test_container_own_pkgs(self):
        root = self.make("large")
        c = root / "container.nix"
        c.write_text(c.read_text().replace(
            "packages = env.rpkgs;", "packages = with env.pkgs.rPackages; [ vegan ];"))
        self.assertHas(audit(root), "CONTAINER_OWN_PKGS", path="container.nix", count=1)

    def test_container_without_default_nix_import(self):
        root = self.make("large")
        (root / "container.nix").write_text(
            "{ pkgs ? import <nixpkgs> { } }:\npkgs.dockerTools.buildImage { name = \"x\"; }\n")
        [f] = self.assertHas(audit(root), "CONTAINER_OWN_PKGS", count=1)
        self.assertIn("default.nix", f.message)

    def test_container_data(self):
        root = self.make("large")
        c = root / "container.nix"
        base = c.read_text()
        for snippet in ("cp -r ${./data} data", "cp -r ${./data-raw} raw", "cp -r ${./.} work"):
            with self.subTest(snippet):
                c.write_text(base.replace("mkdir -p tmp work", "mkdir -p tmp work\n    " + snippet))
                self.assertHas(audit(root), "CONTAINER_DATA", path="container.nix", count=1)
        c.write_text(base.replace("mkdir -p tmp work",
                                  "mkdir -p tmp work\n    # never ${./data}\n"
                                  "    echo ./database.nix ./.github"))
        self.assertLacks(audit(root), "CONTAINER_DATA")


class StoreTest(AuditTest):
    def test_store_yaml_missing(self):
        root = self.make("large")
        (root / "analysis" / "_targets.yaml").unlink()
        report = audit(root)
        self.assertHas(report, "STORE_YAML_MISSING", path="analysis/_targets.yaml", count=1)
        self.assertLacks(report, "SIZE_MISSING_FILES")

    def test_store_yaml_mismatch(self):
        root = self.make("large", addons=("manuscript",))
        (root / "analysis" / "_targets.yaml").write_text("main:\n  store: _targets\n")
        report = audit(root)
        [f] = self.assertHas(report, "STORE_YAML_MISMATCH", path="analysis/_targets.yaml",
                             count=1)
        self.assertIn("../_targets", f.fix)
        (root / "_targets.yaml").write_text("main:\n  store: 'results/store'  # moved\n")
        report = audit(root)
        self.assertHas(report, "STORE_YAML_MISMATCH", path="analysis/_targets.yaml")
        self.assertHas(report, "STORE_YAML_MISMATCH", path="manuscript/_targets.yaml")
        (root / "analysis" / "_targets.yaml").write_text("main:\n  store: ../results/store\n")
        (root / "manuscript" / "_targets.yaml").write_text(
            "# comment\nmain:\n  store: \"../results/store/\"\n")
        self.assertLacks(audit(root), "STORE_YAML_MISMATCH")

    def test_store_default_when_root_yaml_has_no_store(self):
        root = self.make("large")
        (root / "_targets.yaml").write_text("main:\n  reporter_make: silent\n")
        self.assertLacks(audit(root), "STORE_YAML_MISMATCH")

    def test_notebook_store_path(self):
        root = self.make("large")
        nb = root / "analysis" / "results.qmd"
        base = nb.read_text()
        for code in ('targets::tar_read(dataset_summary, store = here::here("_targets"))',
                     'store <- if (dir.exists("_targets")) "_targets" else "../_targets"',
                     "targets::tar_config_set(store = '../_targets')"):
            with self.subTest(code):
                nb.write_text(base + "\n```{r}\n%s\n```\n" % code)
                self.assertHas(audit(root), "NOTEBOOK_STORE_PATH",
                               path="analysis/results.qmd", count=1)

    def test_notebook_store_path_reports_the_first_hit(self):
        root = self.make("large")
        nb = root / "analysis" / "results.qmd"
        base = nb.read_text()
        nb.write_text(base + "\n```{r}\nst <- if (dir.exists(\"_targets\")) \"_targets\" "
                      "else \"../_targets\"\nx <- targets::tar_read(a, store = st)\n```\n")
        line = base.count("\n") + 3
        [f] = self.assertHas(audit(root), "NOTEBOOK_STORE_PATH", count=1)
        self.assertIn("line %d " % line, f.message)

    def test_notebook_store_mentions_that_are_fine(self):
        root = self.make("large")
        nb = root / "analysis" / "results.qmd"
        nb.write_text(nb.read_text() + "\nThe store lives in `_targets/`; see "
                      "\"_targets\" in analysis/_targets.yaml.\n\n```{r}\n"
                      "# store = \"../_targets\" is set by analysis/_targets.yaml\n"
                      "x <- readLines(\"_targets.yaml\")\nidentical(1, 1) == TRUE\n```\n")
        self.assertLacks(audit(root), "NOTEBOOK_STORE_PATH")


class CliTest(AuditTest):
    def test_json_schema_and_exit_codes(self):
        root = self.make("large")
        r = run_cli("audit", root, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(set(data), {"size", "size_source", "findings"})
        self.assertEqual((data["size"], data["size_source"]), ("large", "declared"))
        self.assertEqual(data["findings"], [])
        # A warning alone keeps exit status 0.
        (root / "renv.lock").write_text("{}\n")
        r = run_cli("audit", root, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        [f] = json.loads(r.stdout)["findings"]
        self.assertEqual(set(f), {"code", "severity", "message", "fix", "path"})
        self.assertEqual((f["code"], f["severity"]), ("ENV_RENV", "warning"))
        # An error gives 1.
        (root / "shell.nix").unlink()
        remove_line(root / "DESCRIPTION", r"^Config/compendium/size:")
        r = run_cli("audit", root, "--json")
        self.assertEqual(r.returncode, 1, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["size_source"], "inferred")
        paths = {f["code"]: f["path"] for f in data["findings"]}
        self.assertEqual(paths["ENV_NO_SHELL_NIX"], "shell.nix")
        self.assertIn("SIZE_UNDECLARED", paths)
        for f in data["findings"]:
            self.assertEqual(f["severity"], FINDING_CODES[f["code"]])
        # A finding about the whole project has a null path.
        plain = self.make("small", name="plain", git_repo=False)
        data = json.loads(run_cli("audit", plain, "--json").stdout)
        self.assertEqual([(f["code"], f["path"]) for f in data["findings"]],
                         [("NOT_GIT", None)])

    def test_text_output(self):
        root = self.make("small", git_repo=False)
        (root / "shell.nix").unlink()
        r = run_cli("audit", root)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("ENV_NO_SHELL_NIX", r.stdout)
        self.assertIn("NOT_GIT", r.stdout)
        self.assertIn("size: small (declared)", r.stdout)
        self.assertRegex(r.stdout, r"1 error, 0 warnings, 1 info")
        clean = self.make("small", name="clean")
        r = run_cli("audit", clean)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no findings", r.stdout)

    def test_audit_bad_path(self):
        r = run_cli("audit", self.tmp / "nope")
        self.assertEqual(r.returncode, 2)
        self.assertIn("not a directory", r.stderr)

    def test_adopt_only_changes_size_line(self):
        root = self.tmp / "existing"
        root.mkdir()
        original = ("Package: oldproj\nTitle: An Old Project\nVersion: 1.2.3\n"
                    "Authors@R: person(\"A\", \"B\", role = c(\"aut\", \"cre\"))\n"
                    "Imports: stats,\n        vegan (>= 2.6)\n"
                    "Remotes:  github::someone/thing\nLicense: GPL-3\n"
                    "Config/Needs/website: pkgdown\n")
        desc = root / "DESCRIPTION"
        desc.write_text(original)
        r = run_cli("adopt", root, "--size", "medium")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(desc.read_text(), original + "Config/compendium/size: medium\n")
        self.assertEqual(sorted(p.name for p in root.iterdir()), ["DESCRIPTION"])
        r = run_cli("adopt", root, "--size", "large")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(desc.read_text(), original + "Config/compendium/size: large\n")
        self.assertEqual(get_size(desc), "large")
        self.assertEqual(read_dcf(desc)["Imports"], "stats,\nvegan (>= 2.6)")

    def test_adopt_replaces_size_in_place(self):
        root = self.make("small", git_repo=False)
        desc = root / "DESCRIPTION"
        before = desc.read_text().splitlines()
        self.assertEqual(run_cli("adopt", root, "--size", "large").returncode, 0)
        after = desc.read_text().splitlines()
        self.assertEqual(len(before), len(after))
        changed = [(a, b) for a, b in zip(before, after) if a != b]
        self.assertEqual(changed, [("%s: small" % SIZE_FIELD, "%s: large" % SIZE_FIELD)])

    def test_adopt_errors(self):
        root = self.tmp / "nodesc"
        root.mkdir()
        r = run_cli("adopt", root, "--size", "small")
        self.assertEqual(r.returncode, 2)
        self.assertIn("DESCRIPTION", r.stderr)
        self.assertEqual(list(root.iterdir()), [])
        (root / "DESCRIPTION").write_text("Package: x\n")
        r = run_cli("adopt", root, "--size", "huge")
        self.assertEqual(r.returncode, 2)
        self.assertEqual((root / "DESCRIPTION").read_text(), "Package: x\n")


if __name__ == "__main__":
    unittest.main()
