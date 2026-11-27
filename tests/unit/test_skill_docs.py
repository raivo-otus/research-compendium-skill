"""SKILL.md and references/: the frontmatter rules of the Agent Skills
specification, links in both directions, and agreement with the code (finding
codes, subcommands, site profile keys, the pin)."""
from __future__ import annotations

import argparse
import json
import re
import unittest
from pathlib import Path
from typing import Dict, List

from compendium_lib.audit import FINDING_CODES
from compendium_lib.sizes import ADDONS, PROFILES

from .test_new import load_cli_module

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "research-compendium"
SKILL_MD = SKILL / "SKILL.md"
REFS = SKILL / "references"
PIN = SKILL / "templates" / "pin.json"
PROFILES_DIR = SKILL / "templates" / "profiles"

# The references the plan names; each is linked from SKILL.md.
EXPECTED_REFS = {
    "principles", "sizes-and-layout", "data", "nix-environment",
    "pipeline-and-notebooks", "container-and-hpc", "growing-a-compendium",
    "auditing", "sharing", "ci",
}

# https://agentskills.io/specification: 1-64 characters, a-z, 0-9 and
# hyphens, no leading, trailing or doubled hyphen.
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
AUDIT_HEADING = re.compile(r"^### `([A-Z_]+)` \((error|warning|info)\)\s*$", re.M)


def parse_frontmatter(path: Path) -> Dict[str, str]:
    """The YAML frontmatter between the first two '---' lines, for the subset
    SKILL.md uses: `key: value` lines and block scalars (`>-`, `>`, `|`,
    `|-`) whose lines are indented."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("%s does not start with ---" % path)
    end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    fields: Dict[str, str] = {}
    key, style, block = None, None, []  # type: ignore[var-annotated]

    def flush() -> None:
        if key is None or style is None:
            return
        if style.startswith(">"):
            # Folded: lines join with spaces, a blank line is a line break.
            paras: List[str] = []
            current: List[str] = []
            for b in block:
                if b:
                    current.append(b)
                else:
                    paras.append(" ".join(current))
                    current = []
            paras.append(" ".join(current))
            fields[key] = "\n".join(paras).strip()
        else:
            fields[key] = "\n".join(block).strip()

    for line in lines[1:end]:
        m = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", line)
        if m:
            flush()
            key, value = m.group(1), m.group(2).strip()
            if value in (">", ">-", "|", "|-"):
                style, block = value, []
            else:
                style, block = None, []
                fields[key] = value.strip("\"'")
        elif style is not None:
            block.append(line.strip())
    flush()
    return fields


def doc_files() -> List[Path]:
    return [SKILL_MD] + sorted(REFS.glob("*.md"))


def relative_links(path: Path) -> List[str]:
    """Link targets that point into the skill, without #anchors."""
    out = []
    for target in LINK_RE.findall(path.read_text(encoding="utf-8")):
        if re.match(r"^[a-z]+:", target) or target.startswith("#"):
            continue
        out.append(target.split("#", 1)[0])
    return out


class FrontmatterTest(unittest.TestCase):
    def test_frontmatter(self):
        fm = parse_frontmatter(SKILL_MD)
        self.assertEqual(fm["name"], "research-compendium")
        self.assertEqual(fm["name"], SKILL.name)
        self.assertRegex(fm["name"], NAME_RE)
        self.assertLessEqual(len(fm["name"]), 64)
        self.assertTrue(fm["description"])
        self.assertLessEqual(len(fm["description"]), 1024)
        if "compatibility" in fm:
            self.assertLessEqual(len(fm["compatibility"]), 500)
        # Only fields the specification defines.
        self.assertLessEqual(set(fm), {"name", "description", "license", "compatibility",
                                       "metadata", "allowed-tools"})

    def test_description_excludes_package_development(self):
        desc = parse_frontmatter(SKILL_MD)["description"]
        self.assertIn("CRAN", desc)
        self.assertIn("Bioconductor", desc)
        self.assertRegex(desc, r"Not for [^.]*CRAN")

    def test_description_names_compendium_signals(self):
        desc = parse_frontmatter(SKILL_MD)["description"]
        for signal in ("Config/compendium/size", "default.nix", "analysis/"):
            self.assertIn(signal, desc)

    def test_parser_folds_block_scalars(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "SKILL.md"
            p.write_text("---\nname: x-y\ndescription: >-\n  one\n  two\n\n  three\n"
                         "license: MIT\n---\nbody\n", encoding="utf-8")
            self.assertEqual(parse_frontmatter(p),
                             {"name": "x-y", "description": "one two\nthree", "license": "MIT"})


class LinksTest(unittest.TestCase):
    def test_references_linked_both_ways(self):
        linked = {(SKILL_MD.parent / t).resolve() for t in relative_links(SKILL_MD)}
        present = {p.resolve() for p in REFS.glob("*.md")}
        self.assertEqual({p.stem for p in present}, EXPECTED_REFS)
        self.assertEqual(present - linked, set(), "references not linked from SKILL.md")
        for target in linked:
            self.assertTrue(target.exists(), "SKILL.md links to missing %s" % target)

    def test_every_relative_link_resolves(self):
        for doc in doc_files():
            for target in relative_links(doc):
                with self.subTest(doc=doc.name, target=target):
                    self.assertTrue((doc.parent / target).exists())


class SkillMdTest(unittest.TestCase):
    def test_skill_md_length(self):
        self.assertLessEqual(len(SKILL_MD.read_text(encoding="utf-8").splitlines()), 200)

    def test_verified_against_line(self):
        pin = json.loads(PIN.read_text(encoding="utf-8"))
        lines = [l for l in SKILL_MD.read_text(encoding="utf-8").splitlines()
                 if "Verified against" in l]
        self.assertEqual(len(lines), 1)
        self.assertIn(pin["rev"][:12], lines[0])
        self.assertIn(pin["date"], lines[0])

    def test_every_subcommand_shown(self):
        sub = next(a for a in load_cli_module().build_parser()._actions
                   if isinstance(a, argparse._SubParsersAction))
        text = SKILL_MD.read_text(encoding="utf-8")
        self.assertEqual(set(sub.choices), {"new", "grow", "add", "adopt", "audit"})
        for name in sub.choices:
            self.assertIn("compendium.py %s" % name, text)

    def test_every_addon_named(self):
        text = SKILL_MD.read_text(encoding="utf-8")
        for addon in ADDONS:
            self.assertIn("`%s`" % addon, text)


class ReferencesTest(unittest.TestCase):
    def test_every_finding_code_documented(self):
        text = (REFS / "auditing.md").read_text(encoding="utf-8")
        documented = dict(AUDIT_HEADING.findall(text))
        self.assertEqual(documented, FINDING_CODES)
        # One section per code.
        self.assertEqual(len(AUDIT_HEADING.findall(text)), len(FINDING_CODES))

    def test_site_profile_keys_documented(self):
        text = (REFS / "container-and-hpc.md").read_text(encoding="utf-8")
        for profile in PROFILES:
            self.assertIn(profile, text)
            env = (PROFILES_DIR / ("%s.env" % profile)).read_text(encoding="utf-8")
            for key in re.findall(r"^([A-Z_]+)=", env, re.M):
                with self.subTest(profile=profile, key=key):
                    self.assertIn(key, text)

    def test_principles_cite_the_paper(self):
        text = (REFS / "principles.md").read_text(encoding="utf-8")
        self.assertIn("10.1080/00031305.2017.1375986", text)

    def test_default_pull_needs_asking(self):
        # The default pull brings the store, which holds the data, back from
        # the cluster: the ask-first rule must cover it and offer --code-only.
        skill = SKILL_MD.read_text(encoding="utf-8")
        rule = re.search(r"^7\. \*\*Ask before any data moves.*?(?=^8\. )", skill, re.M | re.S)
        self.assertIsNotNone(rule)
        self.assertIn("pull --code-only", rule.group(0))
        hpc = (REFS / "container-and-hpc.md").read_text(encoding="utf-8")
        ask = re.search(r"\*\*The agent asks the user before any data moves\*\*.*?\n\n", hpc, re.S)
        self.assertIsNotNone(ask)
        self.assertIn("default `pull`", ask.group(0))
        self.assertIn("pull --code-only", ask.group(0))

    def test_one_platform_exception_consistent(self):
        # A package added outside the markers for one platform is an accepted
        # PKG_MISSING_IN_NIX: auditing.md, nix-environment.md and the sharing
        # checklist must all say so.
        audit_doc = (REFS / "auditing.md").read_text(encoding="utf-8")
        section = re.search(r"^### `PKG_MISSING_IN_NIX`.*?(?=^### )", audit_doc, re.M | re.S)
        self.assertIsNotNone(section)
        self.assertIn("one platform", section.group(0))
        self.assertIn("(nix-environment.md)", section.group(0))
        nix_doc = (REFS / "nix-environment.md").read_text(encoding="utf-8")
        broken = re.search(r"^## A package broken on one platform.*?(?=^## )", nix_doc, re.M | re.S)
        self.assertIsNotNone(broken)
        self.assertIn("PKG_MISSING_IN_NIX", broken.group(0))
        self.assertIn("(auditing.md)", broken.group(0))
        sharing = (REFS / "sharing.md").read_text(encoding="utf-8")
        checklist = re.search(r"- \[ \] `audit` shows no errors.*?(?=\n- \[ \])", sharing, re.S)
        self.assertIsNotNone(checklist)
        self.assertIn("PKG_MISSING_IN_NIX", checklist.group(0))

    def test_apptainer_is_the_common_floor(self):
        text = (REFS / "container-and-hpc.md").read_text(encoding="utf-8")
        self.assertTrue("Apptainer is the common floor" in text,
                        "container-and-hpc.md does not say Apptainer is the common floor")

    def test_harness_neutral(self):
        # Any Agent Skills harness can load the skill: the docs speak of "the
        # agent" and need no product-specific feature.
        for doc in doc_files():
            with self.subTest(doc=doc.name):
                self.assertNotRegex(doc.read_text(encoding="utf-8"), r"\bClaude\b")


if __name__ == "__main__":
    unittest.main()
