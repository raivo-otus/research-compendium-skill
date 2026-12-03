from __future__ import annotations

import gzip
import json
import os
import re
import shutil
import stat
import subprocess
import unittest
from pathlib import Path

from compendium_lib import scaffold
from compendium_lib.addons import MANUAL_STEPS, AddResult, add_addon
from compendium_lib.grow import values_from_project
from compendium_lib.render import dest_name, render_text
from compendium_lib.sizes import ADDONS, PROFILES

from .test_large import EMAIL, LARGE_NEW, MEDIUM_NEW
from .test_new import NEW_ARGS, PLACEHOLDER, TEMPLATES, TmpDirTest, run_cli, tree

ADDON_FILES = {
    "ci": [".github/workflows/check.yml"],
    "manuscript": ["manuscript/_targets.yaml", "manuscript/manuscript.qmd",
                   "manuscript/references.bib"],
    "sharing": [".zenodo.json", "CITATION.cff"],
    "hpc": ["hpc/README.md", "hpc/apptainer.sh", "hpc/build_sif.sh", "hpc/check.sbatch",
            "hpc/check_image.sh", "hpc/logs/.gitignore", "hpc/pipeline.sbatch",
            "hpc/site.env.example", "hpc/submit.sh", "hpc/sync.sh"],
}
HPC_SCRIPTS = ["hpc/build_sif.sh", "hpc/check.sbatch", "hpc/check_image.sh",
               "hpc/pipeline.sbatch", "hpc/submit.sh", "hpc/sync.sh"]

# Spec: every profile defines all of these (an empty value is allowed).
PROFILE_KEYS = [
    "SITE_ACCOUNT", "SITE_PARTITION", "SITE_TIME", "SITE_CPUS", "SITE_MEM",
    "SITE_THREADS_PER_WORKER", "SITE_MODULES", "SITE_BIND_CMD", "SITE_TMP_VAR",
    "SITE_DATA_DIR", "SITE_HOST", "SITE_REMOTE_DIR", "SITE_MAIL", "COMPENDIUM_SIF",
]
ASSIGNMENT = re.compile(r'^([A-Z][A-Z0-9_]*)="([^"`$\\]*)"$')

SHARING_TITLE = 'A "Quoted" Title with a back\\slash'


def rel_paths(root: Path, paths):
    return sorted(p.relative_to(root).as_posix() for p in paths)


def clean_env(**extra):
    """The caller's environment without any variable the hpc scripts read."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("SITE_", "COMPENDIUM_", "SLURM_"))}
    env.update(extra)
    return env


def hpc_bash() -> str:
    """The bash that runs the hpc scripts: COMPENDIUM_TEST_BASH, else bash on
    PATH. CI on macOS sets /bin/bash there, the bash 3.2 the scripts are
    written for."""
    return os.environ.get("COMPENDIUM_TEST_BASH") or "bash"


def bash(args, cwd, **env):
    return subprocess.run([hpc_bash()] + [str(a) for a in args], cwd=str(cwd),
                          capture_output=True, text=True, env=clean_env(**env))


def shq(s: str) -> str:
    """Quote like the hpc scripts print commands: only when the shell needs it."""
    if re.fullmatch(r"[A-Za-z0-9_@%+=:,./-]+", s):
        return s
    return "'%s'" % s.replace("'", "'\\''")


def parse_profile(text: str):
    """KEY="value" lines of a profile; any other non-comment line is an error."""
    out = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = ASSIGNMENT.match(line)
        if not m:
            raise ValueError("not a plain KEY=\"value\" line: %r" % line)
        out[m.group(1)] = m.group(2)
    return out


class AddonTestBase(TmpDirTest):
    def new(self, *args, name="proj"):
        root = self.tmp / name
        r = run_cli("new", root, *args, *EMAIL)
        self.assertEqual(r.returncode, 0, r.stderr)
        return root


class AddTest(AddonTestBase):
    def test_add_hpc_requires_large(self):
        root = self.new(*MEDIUM_NEW)
        before = tree(root)
        with self.assertRaisesRegex(
                ValueError, r"^hpc add-on needs a large compendium; run grow --to large first$"):
            add_addon(root, "hpc")
        r = run_cli("add", root, "hpc")
        self.assertEqual(r.returncode, 2)
        self.assertIn("hpc add-on needs a large compendium", r.stderr)
        self.assertEqual(tree(root), before)

    def test_add_hpc_writes_example_not_site_env(self):
        root = self.new(*LARGE_NEW)
        res = add_addon(root, "hpc")
        self.assertIsInstance(res, AddResult)
        self.assertEqual(rel_paths(root, res.added), ADDON_FILES["hpc"])
        self.assertEqual(res.skipped, [])
        self.assertTrue((root / "hpc/site.env.example").is_file())
        self.assertFalse((root / "hpc/site.env").exists())
        # The default profile is the generic SLURM one.
        expected = render_text((TEMPLATES / "profiles/generic-slurm.env").read_text(),
                               values_from_project(root))
        self.assertEqual((root / "hpc/site.env.example").read_text(), expected)
        for rel in HPC_SCRIPTS:
            self.assertTrue(os.stat(root / rel).st_mode & stat.S_IXUSR, rel)
        self.assertIn("hpc/site.env", " ".join(res.manual_steps))

    def test_add_hpc_csc_profile_cli(self):
        root = self.new(*LARGE_NEW)
        r = run_cli("add", root, "hpc", "--profile", "csc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("added hpc/site.env.example", r.stdout)
        self.assertIn("Manual steps:", r.stdout)
        site = parse_profile((root / "hpc/site.env.example").read_text())
        self.assertEqual(site["SITE_BIND_CMD"], "csc-common-bind")
        self.assertEqual(site["COMPENDIUM_SIF"], "examplepkg.sif")

    def test_profile_only_for_hpc(self):
        root = self.new(*LARGE_NEW)
        with self.assertRaisesRegex(ValueError, "profile"):
            add_addon(root, "ci", profile="csc")
        r = run_cli("add", root, "ci", "--profile", "csc")
        self.assertEqual(r.returncode, 2)
        self.assertFalse((root / ".github").exists())

    def test_unknown_addon_and_profile(self):
        root = self.new(*LARGE_NEW)
        with self.assertRaises(ValueError):
            add_addon(root, "docs")
        with self.assertRaises(ValueError):
            add_addon(root, "hpc", profile="nowhere")
        self.assertEqual(run_cli("add", root, "docs").returncode, 2)
        self.assertEqual(run_cli("add", root, "hpc", "--profile", "nowhere").returncode, 2)

    def test_add_not_a_compendium(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        with self.assertRaisesRegex(ValueError, "DESCRIPTION"):
            add_addon(empty, "ci")
        r = run_cli("add", empty, "ci")
        self.assertEqual(r.returncode, 2)
        self.assertIn("DESCRIPTION", r.stderr)
        self.assertEqual(tree(empty), [])

    def test_add_is_idempotent(self):
        root = self.new(*LARGE_NEW)
        for addon in ADDONS:
            first = add_addon(root, addon)
            self.assertEqual(rel_paths(root, first.added), ADDON_FILES[addon], addon)
            self.assertEqual(first.skipped, [], addon)
            second = add_addon(root, addon)
            self.assertEqual(second.added, [], addon)
            self.assertEqual(rel_paths(root, second.skipped), ADDON_FILES[addon], addon)
        r = run_cli("add", root, "ci")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("skipped .github/workflows/check.yml (already exists, kept as is)",
                      r.stdout)

    def test_add_keeps_edited_files(self):
        root = self.new(*NEW_ARGS)
        add_addon(root, "sharing")
        (root / "CITATION.cff").write_text("mine\n")
        add_addon(root, "sharing")
        self.assertEqual((root / "CITATION.cff").read_text(), "mine\n")

    def test_manuscript_adds_nothing_to_description(self):
        root = self.new(*NEW_ARGS)
        before = (root / "DESCRIPTION").read_bytes()
        nix_before = (root / "default.nix").read_bytes()
        res = add_addon(root, "manuscript")
        self.assertEqual(rel_paths(root, res.added), ADDON_FILES["manuscript"])
        self.assertEqual((root / "DESCRIPTION").read_bytes(), before)
        self.assertEqual((root / "default.nix").read_bytes(), nix_before)
        qmd = (root / "manuscript/manuscript.qmd").read_text()
        self.assertIn('title: "An Example Analysis"', qmd)
        self.assertIn("bibliography: references.bib", qmd)
        self.assertIn("@marwick2018", qmd)
        self.assertIn("@", (root / "manuscript/references.bib").read_text())
        self.assertIn("store: ../_targets", (root / "manuscript/_targets.yaml").read_text())

    def test_sharing_metadata(self):
        args = list(NEW_ARGS)
        args[args.index("--title") + 1] = SHARING_TITLE
        root = self.new(*args)
        res = add_addon(root, "sharing")
        self.assertEqual(rel_paths(root, res.added), ADDON_FILES["sharing"])
        zenodo = json.loads((root / ".zenodo.json").read_text())
        self.assertEqual(zenodo["title"], SHARING_TITLE)
        self.assertEqual(zenodo["upload_type"], "software")
        self.assertEqual(zenodo["license"], "mit")
        for creator in zenodo["creators"]:
            self.assertIn("EDIT-ME", creator["name"])
            self.assertIn("EDIT-ME", creator["orcid"])
        cff = (root / "CITATION.cff").read_text()
        self.assertIn("cff-version: 1.2.0", cff)
        self.assertIn('title: "A \\"Quoted\\" Title with a back\\\\slash"', cff)
        self.assertIn("license: MIT", cff)
        authors = cff.split("authors:", 1)[1]
        for key in ("family-names", "given-names", "orcid"):
            self.assertRegex(authors, r'%s: "[^"\n]*EDIT-ME' % key)
        steps = " ".join(res.manual_steps)
        for s in ("EDIT-ME", "CITATION.cff", ".zenodo.json", "ORCID"):
            self.assertIn(s, steps)

    def test_no_placeholder_left_after_every_addon(self):
        root = self.new(*LARGE_NEW)
        for addon in ADDONS:
            add_addon(root, addon)
        for p in root.rglob("*"):
            if p.is_file():
                self.assertIsNone(PLACEHOLDER.search(p.read_text()), p)

    def test_manual_steps_per_addon(self):
        self.assertEqual(set(MANUAL_STEPS), set(ADDONS))
        for addon in ADDONS:
            self.assertTrue(MANUAL_STEPS[addon], addon)
        hpc = " ".join(MANUAL_STEPS["hpc"])
        for s in ("hpc/site.env.example", "hpc/build_sif.sh", "hpc/sync.sh push",
                  "hpc/submit.sh", "--dry-run", "hpc/README.md"):
            self.assertIn(s, hpc)


class NewWithAddonsTest(AddonTestBase):
    def test_new_addons_equals_new_then_add(self):
        direct = self.new(*LARGE_NEW, "--addons", "ci,manuscript,sharing,hpc",
                          "--profile", "csc", name="direct")
        later = self.new(*LARGE_NEW, name="later")
        for addon in ADDONS:
            r = run_cli("add", later, addon, *(["--profile", "csc"] if addon == "hpc" else []))
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(tree(direct), tree(later))
        for rel in tree(direct):
            if rel.endswith("/"):
                continue
            a, b = direct / rel, later / rel
            self.assertEqual(a.read_bytes(), b.read_bytes(), rel)
            self.assertEqual(os.stat(a).st_mode, os.stat(b).st_mode, rel)
        for addon in ADDONS:
            for rel in ADDON_FILES[addon]:
                self.assertTrue((direct / rel).is_file(), rel)

    def test_new_addons_default_profile_and_steps(self):
        root = self.tmp / "proj"
        r = run_cli("new", root, *LARGE_NEW, *EMAIL, "--addons", "hpc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((root / "hpc/site.env.example").read_text(),
                         render_text((TEMPLATES / "profiles/generic-slurm.env").read_text(),
                                     values_from_project(root)))
        self.assertIn("created hpc/submit.sh", r.stdout)
        self.assertIn(MANUAL_STEPS["hpc"][0], r.stdout)

    def test_new_profile_needs_hpc(self):
        root = self.tmp / "proj"
        r = run_cli("new", root, *LARGE_NEW, "--addons", "ci", "--profile", "csc")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--profile", r.stderr)
        self.assertFalse(root.exists())
        r = run_cli("new", root, *LARGE_NEW, "--profile", "csc")
        self.assertEqual(r.returncode, 2)
        self.assertFalse(root.exists())

    def test_new_hpc_below_large(self):
        root = self.tmp / "proj"
        r = run_cli("new", root, *MEDIUM_NEW, "--addons", "ci,hpc")
        self.assertEqual(r.returncode, 2)
        self.assertIn("hpc add-on needs a large compendium", r.stderr)
        self.assertFalse(root.exists())
        values = scaffold.build_values(package="examplepkg", title="T", author_given="Jane",
                                       author_family="Doe", author_email=None, size="medium")
        with self.assertRaisesRegex(ValueError, "needs a large compendium"):
            scaffold.new_compendium(root, size="medium", values=values, addons=("hpc",))
        self.assertFalse(root.exists())

    def test_new_unknown_addon(self):
        root = self.tmp / "proj"
        r = run_cli("new", root, *NEW_ARGS, "--addons", "ci,docs")
        self.assertEqual(r.returncode, 2)
        self.assertIn("docs", r.stderr)
        self.assertFalse(root.exists())

    def test_new_addon_files_join_conflict_check(self):
        root = self.tmp / "proj"
        root.mkdir()
        (root / "CITATION.cff").write_text("mine\n")
        r = run_cli("new", root, *NEW_ARGS, "--addons", "sharing")
        self.assertEqual(r.returncode, 2)
        self.assertIn("CITATION.cff", r.stdout)
        self.assertEqual(tree(root), ["CITATION.cff"])
        self.assertEqual((root / "CITATION.cff").read_text(), "mine\n")

    def test_new_addons_list_is_trimmed_and_deduplicated(self):
        root = self.tmp / "proj"
        r = run_cli("new", root, *NEW_ARGS, "--addons", " ci , ci,sharing,")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((root / ".github/workflows/check.yml").is_file())
        self.assertTrue((root / "CITATION.cff").is_file())


class AddonTemplateTest(unittest.TestCase):
    def test_addon_file_sets(self):
        for addon in ADDONS:
            got = sorted(dest_name(p.relative_to(TEMPLATES / "addons" / addon).as_posix())
                         for p in (TEMPLATES / "addons" / addon).rglob("*") if p.is_file())
            want = [f for f in ADDON_FILES[addon] if f != "hpc/site.env.example"]
            self.assertEqual(got, want, addon)

    def test_templates_use_project_values_only(self):
        # `add` can only offer what values_from_project returns (R18).
        keys = {"package": "examplepkg", "title": "T", "year": "2026", "size": "large",
                "image_name": "examplepkg"}
        files = [p for p in (TEMPLATES / "addons").rglob("*") if p.is_file()]
        files += [p for p in (TEMPLATES / "profiles").rglob("*") if p.is_file()]
        self.assertGreater(len(files), 15)
        for p in files:
            text = p.read_text()
            render_text(text, keys)  # UnknownPlaceholder would raise
            # The title is escaped for double-quoted YAML/JSON strings only.
            for m in re.finditer(r"\{\{title\}\}", text):
                self.assertEqual(text[m.start() - 1], '"', p)
                self.assertEqual(text[m.end()], '"', p)

    def test_profiles_define_all_keys(self):
        self.assertEqual(sorted(p.stem for p in (TEMPLATES / "profiles").glob("*.env")),
                         sorted(PROFILES))
        for profile in PROFILES:
            path = TEMPLATES / "profiles" / ("%s.env" % profile)
            text = path.read_text()
            values = parse_profile(text)
            self.assertEqual(sorted(values), sorted(PROFILE_KEYS), profile)
            # bash reads it the same way, and every key is defined.
            script = '. "$1"; for k in %s; do printf "%%s=%%s\\n" "$k" "${!k-UNSET}"; done' \
                % " ".join(PROFILE_KEYS)
            r = subprocess.run([hpc_bash(), "-c", script, "_", str(path)], capture_output=True,
                               text=True, env=clean_env())
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stderr, "")
            got = dict(line.split("=", 1) for line in r.stdout.splitlines())
            self.assertEqual(got, values, profile)
        csc = (TEMPLATES / "profiles/csc.env").read_text()
        csc_values = parse_profile(csc)
        self.assertEqual(csc_values["SITE_ACCOUNT"], "project_<number>")
        self.assertEqual(csc_values["SITE_BIND_CMD"], "csc-common-bind")
        self.assertEqual(csc_values["SITE_TMP_VAR"], "TMPDIR")
        self.assertEqual(csc_values["SITE_PARTITION"], "small")
        self.assertIn("2026-11-27", csc)
        self.assertIn("https://docs.csc.fi/", csc)

    def test_sync_texts(self):
        hpc = TEMPLATES / "addons/hpc/hpc"
        texts = {
            "sync.sh": (hpc / "sync.sh").read_text(),
            "README.md": (hpc / "README.md").read_text(),
            "manual steps": " ".join(MANUAL_STEPS["hpc"]),
        }
        for profile in PROFILES:
            texts[profile] = (TEMPLATES / "profiles" / ("%s.env" % profile)).read_text()
        for name, text in texts.items():
            flat = " ".join(text.replace("#", " ").split())
            self.assertNotRegex(flat, r"never cop(y|ies) (any )?(data|`data/`)", name)
        # Where sync is explained, the store's contents and the way to keep
        # data on the cluster are too.
        for name in texts:
            flat = " ".join(texts[name].replace("#", " ").split())
            self.assertIn("--code-only", flat, name)
            self.assertRegex(flat, r"store (\([^)]*\) )?holds every target", name)

    def test_ci_template_size_aware(self):
        text = (TEMPLATES / "addons/ci/dot-github/workflows/check.yml").read_text()
        code = [ln for ln in text.splitlines() if not ln.strip().startswith("#")]
        body = "\n".join(code)
        for s in ("make_synthetic", "test_local", "tar_make", "quarto render"):
            self.assertIn(s, body)
        self.assertIn('nix-shell --run "Rscript data-raw/make_synthetic.R"', body)
        for ln in code:
            if "test_local" in ln:
                self.assertIn("[ -d tests ]", ln)
            if "tar_make" in ln:
                self.assertIn("[ -f _targets.R ]", ln)
        self.assertIn("analysis/*.qmd", body)
        self.assertIn("[ -f analysis/_targets.yaml ]", body)
        self.assertIn("cd analysis", body)
        # CI runs on the synthetic data only.
        self.assertNotIn("make_data.R", body)
        self.assertRegex(body, r"(?m)^on:\n  push:\n  pull_request:")
        # Actions are pinned by release tag.
        self.assertRegex(body, r"uses: cachix/install-nix-action@v\d+")
        self.assertRegex(body, r"uses: actions/checkout@v\d+")


# hpc/sync.sh (and the others, when run by hand) may run on macOS, whose
# /bin/bash is 3.2. Constructs from bash 4.0 and later, with the version
# that brought them:
BASH4_CONSTRUCTS = {
    r"\bmapfile\b|\breadarray\b": "mapfile/readarray (4.0)",
    r"\b(?:declare|local|typeset)\s+-\w*A": "associative arrays (4.0)",
    r"\b(?:declare|local|typeset)\s+-\w*n\b": "namerefs (4.3)",
    r"\$\{[A-Za-z_]\w*(?:\[[^]]*\])?(?:\^\^?|,,?)\}": "case conversion ${v,,} ${v^^} (4.0)",
    r"\[\[\s+-v\s": "[[ -v ]] (4.2)",
    r"\|&": "|& (4.0)",
    r";;?&": ";& and ;;& in case (4.0)",
    r"&>>": "&>> (4.0)",
    r"\$\{[A-Za-z_]\w*\[\s*-\d+\s*\]\}": "negative array index (4.3)",
    r"\$\{[A-Za-z_]\w*@[QEPAKaULuk]\}": "${v@Q} transformations (4.4)",
    r"\bprintf\s+-v\s+\w+\[": "printf -v into an array element (4.1)",
    r"\bcoproc\b|\bwait\s+-n\b|\$BASHPID|\$EPOCH\w+": "coproc, wait -n, BASHPID, EPOCH* (4.0+)",
    r"shopt\s+-s\s+(?:globstar|lastpipe|autocd)": "shopt globstar/lastpipe/autocd (4.0+)",
}
# "${a[@]}" (or a slice of it) where the array may be empty.
ARRAY_EXPANSION = re.compile(r'"\$\{([A-Za-z_]\w*)\[[@*]\][^}]*\}"')


class HpcBashCompatTest(unittest.TestCase):
    """Static checks: no running bash 3.2 here (the macOS CI job runs the
    script tests with it)."""

    def scripts(self):
        d = TEMPLATES / "addons/hpc/hpc"
        files = sorted(d.glob("*.sh")) + sorted(d.glob("*.sbatch"))
        self.assertGreaterEqual(len(files), 7)
        for path in files:
            for n, line in enumerate(path.read_text().splitlines(), 1):
                if not line.lstrip().startswith("#"):
                    yield "%s:%d" % (path.name, n), line

    def test_no_bash4_constructs(self):
        for where, line in self.scripts():
            for pattern, what in BASH4_CONSTRUCTS.items():
                self.assertIsNone(re.search(pattern, line), "%s uses %s: %s" % (where, what, line))

    def test_construct_patterns_match_examples(self):
        examples = ["mapfile -t lines < f", "declare -A map", "local -n ref=x", 'x="${v,,}"',
                    'x="${v^^}"', "[[ -v name ]]", "a |& b", "  x) foo ;&", "  x) foo ;;&",
                    "cmd &>> log", 'x="${a[-1]}"', 'x="${v@Q}"', "printf -v a[0] x",
                    "wait -n", "shopt -s globstar"]
        for line in examples:
            self.assertTrue(any(re.search(p, line) for p in BASH4_CONSTRUCTS), line)
        for line in ['echo "${names:+, }"', 'x=${a[@]+"${a[@]}"}', "n=${#a[@]}", "a && b"]:
            self.assertFalse(any(re.search(p, line) for p in BASH4_CONSTRUCTS), line)

    def test_array_expansions_are_guarded(self):
        # Under set -u, bash before 4.4 reports "${a[@]}" as an unbound
        # variable when a is empty. Every expansion is written
        # ${a[@]+"${a[@]}"}, which expands to nothing for an empty array.
        # The rule covers every array, not only those that can be empty
        # today, so a later edit cannot reintroduce the bug unnoticed.
        for where, line in self.scripts():
            for m in ARRAY_EXPANSION.finditer(line):
                guard = "${%s[@]+" % m.group(1)
                self.assertTrue(line[:m.start()].endswith(guard),
                                "%s: unguarded %s" % (where, m.group(0)))


class HpcScriptTest(AddonTestBase):
    """A large compendium with the hpc add-on (CSC profile) and a site.env."""

    project_name = "proj"

    def setUp(self):
        super().setUp()
        # The scripts print the physical path; macOS's temporary directory is
        # behind a symbolic link (/var -> /private/var).
        self.root = self.new(*LARGE_NEW, "--addons", "hpc", "--profile", "csc",
                             name=self.project_name).resolve()
        shutil.copy(self.root / "hpc/site.env.example", self.root / "hpc/site.env")

    def set_site(self, **values):
        path = self.root / "hpc/site.env"
        text = path.read_text()
        for key, value in values.items():
            text, n = re.subn(r'(?m)^%s=".*"$' % key, '%s="%s"' % (key, value), text)
            self.assertEqual(n, 1, key)
        path.write_text(text)

    def fake_bin(self, name, body):
        bindir = self.tmp / "bin"
        bindir.mkdir(exist_ok=True)
        path = bindir / name
        path.write_text("#!/usr/bin/env bash\n" + body)
        path.chmod(0o755)
        return {"PATH": "%s%s%s" % (bindir, os.pathsep, os.environ.get("PATH", "")),
                "FAKE_LOG": str(self.tmp / ("%s.log" % name))}

    def log(self, name):
        p = self.tmp / ("%s.log" % name)
        return p.read_text() if p.exists() else ""

    def test_submit_dry_run(self):
        r = bash(["hpc/submit.sh", "all", "--dry-run"], self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.assertIn("--account=project_<number>", out)
        self.assertIn("--dependency=afterok:", out)
        for s in ("--partition=small", "--time=", "--cpus-per-task=", "--mem=",
                  "--job-name=examplepkg-check", "--job-name=examplepkg-pipeline",
                  "hpc/check.sbatch", "hpc/pipeline.sbatch", "--output=hpc/logs/"):
            self.assertIn(s, out)
        self.assertNotIn("--mail-user", out)  # SITE_MAIL is empty in the CSC profile
        lines = [ln for ln in out.splitlines() if ln.startswith("sbatch ")]
        self.assertEqual(len(lines), 2)
        self.assertIn("check.sbatch", lines[0])
        self.assertIn("pipeline.sbatch", lines[1])
        self.assertIn("placeholder", r.stderr)  # project_<number> is not filled in yet

    def test_submit_mail_and_targets(self):
        self.set_site(SITE_MAIL="someone@example.org")
        r = bash(["hpc/submit.sh", "pipeline", "dataset", "dataset_summary", "--dry-run"],
                 self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--mail-user=someone@example.org --mail-type=END,FAIL", r.stdout)
        self.assertRegex(r.stdout, r"hpc/pipeline\.sbatch dataset dataset_summary\n")
        self.assertNotIn("--dependency", r.stdout)
        bad = bash(["hpc/submit.sh", "pipeline", 'x");system("id', "--dry-run"], self.root)
        self.assertEqual(bad.returncode, 2)
        self.assertEqual(bash(["hpc/submit.sh", "check", "dataset", "--dry-run"],
                              self.root).returncode, 2)
        self.assertEqual(bash(["hpc/submit.sh", "everything", "--dry-run"],
                              self.root).returncode, 2)

    def test_submit_needs_site_env(self):
        (self.root / "hpc/site.env").unlink()
        r = bash(["hpc/submit.sh", "all", "--dry-run"], self.root)
        self.assertEqual(r.returncode, 2)
        self.assertIn("site.env.example", r.stderr)

    def test_submit_refuses_placeholders(self):
        fake = self.fake_bin("sbatch", 'echo "$*" >> "$FAKE_LOG"; echo "4242;cluster"\n')
        r = bash(["hpc/submit.sh", "all"], self.root, **fake)
        self.assertEqual(r.returncode, 2)
        self.assertIn("SITE_ACCOUNT", r.stderr)
        self.assertEqual(self.log("sbatch"), "")

    def test_submit_all_chains_jobs(self):
        fake = self.fake_bin("sbatch", 'echo "$*" >> "$FAKE_LOG"; echo "4242;cluster"\n')
        self.set_site(SITE_ACCOUNT="project_x")
        (self.root / "examplepkg.sif").write_text("image")
        r = bash(["hpc/submit.sh", "all", "dataset_summary"], self.root, **fake)
        self.assertEqual(r.returncode, 0, r.stderr)
        calls = self.log("sbatch").splitlines()
        self.assertEqual(len(calls), 2)
        self.assertIn("--parsable", calls[0])
        self.assertTrue(calls[0].endswith("hpc/check.sbatch"))
        self.assertIn("--dependency=afterok:4242 ", calls[1])
        self.assertTrue(calls[1].endswith("hpc/pipeline.sbatch dataset_summary"))
        self.assertIn("--chdir=%s" % self.root, calls[1])

    def test_submit_needs_image(self):
        fake = self.fake_bin("sbatch", 'echo "$*" >> "$FAKE_LOG"; echo 1\n')
        self.set_site(SITE_ACCOUNT="project_x")
        r = bash(["hpc/submit.sh", "check"], self.root, **fake)
        self.assertEqual(r.returncode, 2)
        self.assertIn("examplepkg.sif", r.stderr)
        self.assertIn("build_sif.sh", r.stderr)
        self.assertEqual(self.log("sbatch"), "")

    REMOTE = "user@example.org:/scratch/p/examplepkg"
    DATA_RULES = ["--include=/data-raw/*.R", "--include=/data-raw/README.md",
                  "--include=/data-raw/MANIFEST*", "--exclude=/data-raw/*", "--exclude=/data"]
    CODE_EXCLUDES = ["--exclude=/.git/", "--exclude=/_targets/", "--exclude=/result",
                     "--exclude=/result-*", "--exclude=*.sif", "--exclude=/.direnv/",
                     "--exclude=/hpc/site.env",
                     # Rendered output can show individual-level data: it stays
                     # where it was rendered, as the advice to render on the
                     # cluster assumes.
                     "--exclude=/analysis/*.html", "--exclude=/analysis/*_files/",
                     "--exclude=/manuscript/*.docx", "--exclude=_freeze/"]

    def sync(self, *args, **env):
        self.set_site(SITE_HOST="user@example.org", SITE_REMOTE_DIR="/scratch/p/examplepkg")
        return bash(["hpc/sync.sh"] + list(args), self.root, **env)

    def rsync_lines(self, out):
        lines = out.splitlines()
        self.assertTrue(lines and all(ln.startswith("rsync ") for ln in lines), out)
        return lines

    def assert_code_rules(self, line, data=True):
        for s in self.CODE_EXCLUDES:
            self.assertIn(s, line)
        if data:
            # rsync uses the first rule that matches: the tracked data-raw files
            # are included before the rest of data-raw/ is excluded.
            pos = [line.index(" %s " % shq(r)) for r in self.DATA_RULES]
            self.assertEqual(pos, sorted(pos), line)
        else:
            for r in self.DATA_RULES:
                self.assertNotIn(" %s " % shq(r), line)
        self.assertIn("--update", line)
        self.assertNotIn("--delete", line)

    def test_sync_excludes_data_by_default(self):
        # push: code only, one rsync.
        r = self.sync("push", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        [code] = self.rsync_lines(r.stdout)
        self.assert_code_rules(code)
        self.assertTrue(code.endswith(" %s %s/" % (shq("%s/" % self.root), self.REMOTE)), code)
        # pull: code, then the store mirrored as a unit (--delete, no --update).
        pull = self.sync("pull", "--dry-run")
        self.assertEqual(pull.returncode, 0, pull.stderr)
        code, store = self.rsync_lines(pull.stdout)
        self.assert_code_rules(code)
        self.assertTrue(code.endswith(" %s/ %s" % (self.REMOTE, shq("%s/" % self.root))), code)
        self.assertEqual(store, "rsync -av --delete %s/_targets/ %s"
                         % (self.REMOTE, shq("%s/_targets/" % self.root)))
        self.assertIn("--code-only", pull.stderr)  # says how to keep the local store

    def test_sync_store_options(self):
        r = self.sync("pull", "--code-only", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        [code] = self.rsync_lines(r.stdout)
        self.assert_code_rules(code)
        (self.root / "_targets").mkdir()
        r = self.sync("push", "--with-store", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        code, store = self.rsync_lines(r.stdout)
        self.assert_code_rules(code)
        self.assertEqual(store, "rsync -av --delete %s %s/_targets/"
                         % (shq("%s/_targets/" % self.root), self.REMOTE))
        self.assertIn("WARNING", r.stderr)
        # Each option applies to one direction only.
        for args in (["push", "--code-only"], ["pull", "--with-store"]):
            bad = self.sync(*args, "--dry-run")
            self.assertEqual(bad.returncode, 2, args)
            self.assertEqual(bad.stdout, "", args)

    def test_sync_with_data_needs_confirmation(self):
        r = self.sync("push", "--with-data", "--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertIn("WARNING", r.stderr)
        self.assertIn("COMPENDIUM_SYNC_DATA=yes", r.stderr)
        self.assertEqual(r.stdout, "")
        ok = self.sync("push", "--with-data", "--dry-run", COMPENDIUM_SYNC_DATA="yes")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn("WARNING", ok.stderr)
        [code] = self.rsync_lines(ok.stdout)
        self.assert_code_rules(code, data=False)

    def test_sync_real_transfers(self):
        """push and pull with a real rsync, to a directory on this machine.
        RSYNC_RSH stands in for ssh and runs the remote rsync here."""
        # Any rsync: samba rsync on Linux, openrsync (/usr/bin/rsync) on macOS.
        if shutil.which("rsync") is None:
            self.skipTest("rsync not available")
        fake_ssh = self.tmp / "fake-ssh"
        fake_ssh.write_text(
            "#!/bin/sh\n# drop ssh's options and the host, run the command here\n"
            "while [ $# -gt 0 ]; do\n"
            "  case $1 in -l) shift 2 ;; -*) shift ;; *) shift; break ;; esac\n"
            "done\nexec \"$@\"\n")
        fake_ssh.chmod(0o755)
        remote = self.tmp / "remote"
        self.set_site(SITE_HOST="user@example.org", SITE_REMOTE_DIR=str(remote))
        env = {"RSYNC_RSH": str(fake_ssh)}

        def run(*args):
            r = bash(["hpc/sync.sh"] + list(args), self.root, **env)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            return r

        def files(d):
            return sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file())

        root = self.root
        (root / "data-raw/raw.csv").write_text("raw\n")
        (root / "data-raw/MANIFEST.sha256").write_text("sums\n")
        (root / "data-raw/sub").mkdir()
        (root / "data-raw/sub/x.R").write_text("# not tracked by git either\n")
        (root / "data/dataset.rds").write_text("local data\n")
        (root / "_targets/objects").mkdir(parents=True)
        (root / "_targets/objects/local_only").write_text("local\n")

        run("push")
        got = files(remote)
        for rel in ("DESCRIPTION", "R/object_summary.R", "_targets.R", "hpc/submit.sh",
                    "data-raw/make_data.R", "data-raw/make_synthetic.R", "data-raw/README.md",
                    "data-raw/MANIFEST.sha256"):
            self.assertIn(rel, got)
        for rel in got:
            self.assertFalse(rel.startswith(("data/", "_targets/", "data-raw/sub/")), rel)
        self.assertNotIn("data-raw/raw.csv", got)
        self.assertNotIn("hpc/site.env", got)

        # The cluster ran the pipeline; meanwhile a newer local store appeared.
        (remote / "_targets/objects").mkdir(parents=True)
        (remote / "_targets/meta").mkdir()
        (remote / "_targets/objects/dataset_summary").write_text("cluster\n")
        (remote / "_targets/meta/meta").write_text("cluster meta\n")
        (remote / "data/dataset.rds").parent.mkdir()
        (remote / "data/dataset.rds").write_text("cluster data\n")
        (remote / "data-raw/raw.csv").write_text("cluster raw\n")
        newer = root / "_targets/objects/dataset_summary"
        newer.write_text("local, newer\n")
        os.utime(newer, (newer.stat().st_atime + 3600, newer.stat().st_mtime + 3600))

        run("pull")
        # The store is the cluster's, as a whole: no local objects mixed in,
        # newer or not.
        self.assertEqual(files(root / "_targets"), files(remote / "_targets"))
        self.assertEqual((root / "_targets/objects/dataset_summary").read_text(), "cluster\n")
        # Data stays where it is.
        self.assertEqual((root / "data/dataset.rds").read_text(), "local data\n")
        self.assertEqual((root / "data-raw/raw.csv").read_text(), "raw\n")

        (remote / "_targets/objects/later").write_text("cluster\n")
        (remote / "analysis/results.html").write_text("rendered on the cluster\n")
        run("pull", "--code-only")
        self.assertFalse((root / "_targets/objects/later").exists())
        self.assertFalse((root / "analysis/results.html").exists())

        (root / "_targets/objects/from_laptop").write_text("laptop\n")
        r = run("push", "--with-store")
        self.assertIn("WARNING", r.stderr)
        self.assertEqual(files(remote / "_targets"), files(root / "_targets"))
        self.assertFalse((remote / "_targets/objects/later").exists())
        self.assertEqual((remote / "data/dataset.rds").read_text(), "cluster data\n")

        # data/ as a link to scratch storage stays behind too, not copied as a link.
        shutil.rmtree(str(root / "data"))
        scratch = self.tmp / "scratch data"
        scratch.mkdir()
        (scratch / "dataset.rds").write_text("scratch data\n")
        (root / "data").symlink_to(scratch)
        shutil.rmtree(str(remote / "data"))
        run("push")
        self.assertFalse(os.path.lexists(str(remote / "data")))

    def test_sync_stops_on_rsync_without_options(self):
        """An rsync that lacks an option sync.sh uses (OpenBSD's openrsync has
        no --update) stops it with a clear message before anything is copied."""
        fake_bin = self.tmp / "bin"
        fake_bin.mkdir()
        log = self.tmp / "rsync-calls"
        fake = fake_bin / "rsync"
        fake.write_text(
            "#!/bin/sh\n"
            "case $1 in --version) echo 'openrsync: protocol version 27'; exit 0 ;; esac\n"
            "echo \"$*\" >> '%s'\n"
            "for a in \"$@\"; do\n"
            "  case $a in --update) echo \"unrecognized option '--update'\" >&2; exit 1 ;; esac\n"
            "done\n" % log)
        fake.chmod(0o755)
        path = "%s%s%s" % (fake_bin, os.pathsep, os.environ.get("PATH", ""))
        for args in (["push"], ["pull"]):
            if log.exists():
                log.unlink()
            r = self.sync(*args, PATH=path)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("openrsync: protocol version 27", r.stderr)
            self.assertIn("--update", r.stderr)
            self.assertIn("nix shell nixpkgs#rsync", r.stderr)
            # Only the probe ran, between two local folders.
            calls = log.read_text().splitlines()
            self.assertEqual(len(calls), 1, calls)
            self.assertNotIn("example.org", calls[0])

    def test_sync_needs_host(self):
        r = bash(["hpc/sync.sh", "push"], self.root)  # host still <...>
        self.assertEqual(r.returncode, 2)
        self.assertIn("SITE_HOST", r.stderr)
        self.set_site(SITE_HOST="user@example.org", SITE_REMOTE_DIR="/scratch/my dir")
        r = bash(["hpc/sync.sh", "push", "--dry-run"], self.root)
        self.assertEqual(r.returncode, 2)
        self.assertIn("SITE_REMOTE_DIR", r.stderr)
        self.assertEqual(bash(["hpc/sync.sh", "upload"], self.root).returncode, 2)

    def binds(self, project, **env):
        script = ('. hpc/apptainer.sh; compendium_binds "$1" || exit $?; '
                  'printf "%s\\n" "${COMPENDIUM_BINDS[@]}"')
        return bash(["-c", script, "_", project], self.root, **env)

    def test_binds(self):
        r = self.binds("/p q")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), ["--bind", "/p q:/work"])
        project = self.tmp / "p q"
        project.mkdir()
        data = self.tmp / "shared data"
        data.mkdir()
        r = self.binds(str(project), SITE_TMP_VAR="JOB_TMP", JOB_TMP="/local/job 1",
                       SITE_BIND_CMD="echo /scratch,/projappl", SITE_DATA_DIR=str(data))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), [
            "--bind", "%s:/work" % project, "--bind", "/local/job 1:/tmp",
            "--bind", "/scratch,/projappl", "--bind", "%s:/work/data" % data])
        # The mount point for the data must exist in the project (sync never copies data/).
        self.assertTrue((project / "data").is_dir())
        # The job-local directory is bound only when it is set and is not /tmp.
        for tmp in ("/tmp", ""):
            r = self.binds("/p", SITE_TMP_VAR="JOB_TMP", JOB_TMP=tmp)
            self.assertEqual(r.stdout.splitlines(), ["--bind", "/p:/work"], tmp)
        # Apptainer splits bind specs at ':' and ','.
        self.assertNotEqual(self.binds("/a:b").returncode, 0)
        self.assertNotEqual(self.binds("/p", SITE_BIND_CMD="false").returncode, 0)
        self.assertNotEqual(self.binds("/p", SITE_DATA_DIR=str(self.tmp / "missing")).returncode,
                            0)
        self.assertNotEqual(self.binds("/p", SITE_TMP_VAR="not a name").returncode, 0)

    def test_pipeline_dry_run(self):
        self.set_site(SITE_THREADS_PER_WORKER="2", SITE_BIND_CMD="echo /scratch,/projappl")
        r = bash(["hpc/pipeline.sbatch", "dataset", "dataset_summary"], self.root,
                 COMPENDIUM_DRY_RUN="1", SLURM_CPUS_PER_TASK="8", TMPDIR="/local/job")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = [ln for ln in r.stdout.splitlines() if ln.startswith("apptainer ")]
        self.assertEqual(len(lines), 1, r.stdout)
        cmd = lines[0]
        self.assertTrue(cmd.startswith("apptainer run --cleanenv --bind %s "
                                       % shq("%s:/work" % self.root)), cmd)
        for s in ("--bind /local/job:/tmp", "--bind /scratch,/projappl", "--pwd /work",
                  "--env COMPENDIUM_WORKERS=4", "--env OMP_NUM_THREADS=2",
                  " examplepkg.sif Rscript -e ",
                  # Bare names: Apptainer's OCI runscript passes arguments through
                  # sh eval inside double quotes, which would strip quoted strings.
                  "'targets::tar_make(names = c(dataset, dataset_summary))'"):
            self.assertIn(s, cmd)
        self.assertNotIn('"', cmd)

    def test_pipeline_dry_run_defaults(self):
        self.set_site(SITE_BIND_CMD="", SITE_TMP_VAR="")
        r = bash(["hpc/pipeline.sbatch"], self.root, COMPENDIUM_DRY_RUN="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        cmd = r.stdout.strip().splitlines()[-1]
        self.assertTrue(cmd.endswith("--env COMPENDIUM_WORKERS=1 --env OMP_NUM_THREADS=1 "
                                     "examplepkg.sif"), cmd)
        bad = bash(["hpc/pipeline.sbatch", "a b"], self.root, COMPENDIUM_DRY_RUN="1")
        self.assertEqual(bad.returncode, 2)

    def test_pipeline_modules(self):
        self.set_site(SITE_BIND_CMD="", SITE_MODULES="apptainer/1.5 squashfs")
        r = bash(["hpc/pipeline.sbatch"], self.root, COMPENDIUM_DRY_RUN="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("module load apptainer/1.5 squashfs\n", r.stdout)
        # Only blanks: no modules, and no empty-array error.
        self.set_site(SITE_MODULES="   ")
        r = bash(["hpc/pipeline.sbatch"], self.root, COMPENDIUM_DRY_RUN="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("module load", r.stdout)

    def test_pipeline_missing_bind_command_fails(self):
        # The CSC profile's csc-common-bind exists only on CSC machines.
        r = bash(["hpc/pipeline.sbatch"], self.root, COMPENDIUM_DRY_RUN="1")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("csc-common-bind", r.stderr)

    def test_build_sif(self):
        fake = self.fake_bin("apptainer", (
            'echo "$*" >> "$FAKE_LOG"\n'
            'if [ "$1" = build ]; then\n'
            '  od -An -tx1 -N2 "${3#docker-archive://}" | tr -d " \\n" >> "$FAKE_LOG"\n'
            '  echo >> "$FAKE_LOG"; echo sif > "$2"\n'
            'fi\n'))
        tar_bytes = b"ustar-like plain archive"
        (self.root / "image.tar.gz").write_bytes(gzip.compress(tar_bytes))
        r = bash(["hpc/build_sif.sh", "image.tar.gz", "out one.sif"], self.root, **fake)
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self.log("apptainer").splitlines()
        self.assertTrue(log[0].startswith("build out one.sif docker-archive://"), log)
        self.assertTrue(log[0].endswith(".tar"), log)
        self.assertNotEqual(log[1], "1f8b")  # decompressed before apptainer sees it
        self.assertTrue((self.root / "out one.sif").is_file())
        # A plain tar goes through as is; the default output is COMPENDIUM_SIF.
        (self.root / "image.tar").write_bytes(tar_bytes)
        r = bash(["hpc/build_sif.sh", "image.tar"], self.root, **fake)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.root / "examplepkg.sif").is_file())
        # Never overwrites an image.
        r = bash(["hpc/build_sif.sh", "image.tar"], self.root, **fake)
        self.assertEqual(r.returncode, 2)
        self.assertIn("exists", r.stderr)
        self.assertEqual(bash(["hpc/build_sif.sh", "missing.tar"], self.root, **fake).returncode,
                         2)

    def check_image(self, **env):
        self.set_site(SITE_BIND_CMD="")
        (self.root / "app.sif").write_text("image")
        fake = self.fake_bin("apptainer", (
            'args="$*"; echo "${args//$\'\\n\'/ }" >> "$FAKE_LOG"\n'  # one line per call
            'case " $* " in *" fc-match "*) [ -z "${FAIL_FONTS:-}" ] || exit 1; '
            'echo "DejaVuSans.ttf: \\"DejaVu Sans\\" \\"Book\\"";; esac\n'))
        fake.update(env)
        return bash(["hpc/check_image.sh", "app.sif"], self.root, **fake)

    def test_check_image_runs_every_check(self):
        r = self.check_image()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        calls = self.log("apptainer").splitlines()
        prefix = "exec --cleanenv --bind %s:/work" % self.root
        for c in calls:
            self.assertTrue(c.startswith(prefix), c)
            self.assertIn(" --pwd /work app.sif ", c)
        joined = "\n".join(calls)
        for s in ("R.version.string", "DESCRIPTION", "requireNamespace", "fc-match sans",
                  "testthat::test_local()"):
            self.assertIn(s, joined)

    def test_check_image_fails_on_any_failure(self):
        r = self.check_image(FAIL_FONTS="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("fc-match", r.stdout + r.stderr)
        # The other checks still ran.
        self.assertIn("testthat::test_local()", self.log("apptainer"))


class HpcScriptSpacePathTest(HpcScriptTest):
    """The same scripts in a project whose path contains a space."""

    project_name = "My Project"

    def test_submit_dry_run_space_path(self):
        self.assertIn(" ", str(self.root))
        r = bash(["hpc/submit.sh", "all", "--dry-run"], self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--account=project_<number>", r.stdout)
        self.assertIn("--dependency=afterok:", r.stdout)
        self.assertIn("'--chdir=%s'" % self.root, r.stdout)


if __name__ == "__main__":
    unittest.main()
