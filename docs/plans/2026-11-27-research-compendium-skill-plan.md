# research-compendium skill Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and release-prepare an open-source Agent Skill, `research-compendium`, that guides agents through creating, working in, growing, auditing, running and sharing R research compendia with a Nix environment, {targets} for large projects, an OCI image and an optional HPC add-on.

**Architecture:** One skill directory (`research-compendium/`) holding a short `SKILL.md`, topic `references/`, file `templates/` (size layers, add-ons, demo layer, HPC profiles) and a stdlib-only Python CLI (`scripts/compendium.py` + `scripts/compendium_lib/`) with subcommands `new`, `grow`, `add`, `adopt`, `audit`. The repo around it adds unit tests, an end-to-end script that builds real Nix environments, agent-behaviour evals, a leak guard, an installer and the README.

**Tech Stack:** Python ≥ 3.9 (stdlib only, `unittest`), plain Nix (`nix-shell`, `nix-build`, `dockerTools`), R + {targets}/{tarchetypes}/{crew}/{testthat}/{pkgload}/{here}, Quarto, Apptainer, Bash, GitHub Actions.

**Spec:** `docs/design/2026-11-27-research-compendium-skill-design.md` (read it before any task; section numbers below refer to it).

## Global Constraints

- Skill dir `research-compendium/`; `SKILL.md` frontmatter `name: research-compendium` (lowercase + hyphens, ≤ 64 chars, equals folder name); `description` ≤ 1024 chars.
- No Claude-only features required (no hooks, slash commands or subagents in the skill).
- Scripts: Python 3 standard library only, must run on Python 3.9 (`from __future__ import annotations`; no `match`).
- Plain Nix, no flakes; every compendium works with `nix-shell` and direnv `use nix`.
- Platforms: x86_64-linux and aarch64-darwin fully supported; the image targets `x86_64-linux` by default.
- `default.nix` is a function `{ system ? builtins.currentSystem }:` returning `{ pkgs, rpkgs, devOnly, system_packages, shell }`; `shell.nix` is `(import ./default.nix { }).shell`; `container.nix` imports `./default.nix` and never restates packages.
- No data file is ever tracked by git (raw or derived); data never enters an image. Only scripts, `data-raw/README.md` and `data-raw/MANIFEST*` are tracked under `data-raw/`.
- Size is recorded in DESCRIPTION as `Config/compendium/size: small|medium|large`. `hpc` add-on requires large.
- DESCRIPTION: Imports = packages `R/` uses; Suggests = packages used only by tests, notebooks, pipeline. Dev tools (`languageserver`, `roxygen2`) live only in `devOnly` in `default.nix`.
- `R CMD check --no-manual` on medium/large scaffolds: no ERROR, no WARNING, NOTEs only from `tests/e2e/check-notes-allowlist.txt`.
- Privacy: no personal names, e-mails, home paths, cluster account/project numbers, project/cohort/dataset names or findings anywhere in tracked files or history. Never copy text from the author's projects (see `docs/design/sources.local.md`, which is gitignored).
- Licence MIT for the whole repo. Repo `research-compendium-skill`.
- Every template file carries short comments explaining *why* each non-obvious setting exists (spec §7.3).
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Ask the user before any outward-facing action (creating a GitHub repo, pushing, publishing).

## Review Focus

- Scaffolding into a non-empty directory that already holds some of the files: nothing is written, the conflicting paths are listed, exit 2. (Task 2 `test_apply_plan_conflict_atomic`, Task 4 `test_new_conflict_writes_nothing`.)
- Paths containing spaces (common on macOS): `new`, `grow`, `audit` and every shell script work. (Task 2 `test_apply_plan_path_with_spaces`, Task 4 `test_new_path_with_spaces`, Task 7 shellcheck + `test_submit_dry_run_space_path`, Task 11 e2e workdir contains a space.)
- R package names with dots (`data.table`) and markerless, hand-edited `default.nix`: mapping is `data_table`; `grow` never corrupts a file it cannot parse and prints the manual edit instead. (Task 3 `test_r_to_nix_dots`, `test_read_rpkgs_fallback_without_markers`; Task 5 `test_grow_without_markers_leaves_default_nix`.)
- Auditing a project that is not (yet) a git repository: git checks are skipped with one `NOT_GIT` info finding; all other checks still run. (Task 9 `test_audit_not_git`.)
- Data that was committed once and later removed, or data under unusual names (`data-raw/sub/x.csv.gz`): detected by path, not extension. (Task 9 `test_data_in_history`, `test_data_tracked_any_extension`.)

---

## File Structure

```
research-compendium-skill/
├── README.md  LICENSE  CITATION.cff  CHANGELOG.md  install.sh  .gitignore
├── .github/workflows/ci.yml            unit (linux+macos), leak, e2e-linux, e2e-macos
├── tools/leak_check.py                 generic patterns + local .leak-denylist
├── tools/install-hooks.sh              installs pre-commit hook running leak_check --staged
├── research-compendium/                THE SKILL
│   ├── SKILL.md
│   ├── references/{principles,sizes-and-layout,data,nix-environment,
│   │   pipeline-and-notebooks,container-and-hpc,growing-a-compendium,
│   │   auditing,sharing,ci}.md
│   ├── templates/
│   │   ├── pin.json                    {"rev","sha256","branch","date"}
│   │   ├── small/  medium/  large/     size layers (overlays, cumulative)
│   │   ├── addons/{ci,manuscript,sharing,hpc}/
│   │   ├── profiles/{generic-slurm,csc}.env
│   │   └── demo/{small,medium,large}/  demo overlays
│   └── scripts/
│       ├── compendium.py               argparse CLI
│       └── compendium_lib/
│           ├── __init__.py
│           ├── sizes.py                size/addon model, package sets, required files
│           ├── render.py               placeholder rendering, dot- names, atomic writes
│           ├── description.py          DESCRIPTION (DCF) read/edit/format
│           ├── nixenv.py               rpkgs block read/edit, R→nix names, env shape
│           ├── scaffold.py             new
│           ├── grow.py                 grow
│           ├── addons.py               add
│           ├── gitinfo.py              git queries via subprocess
│           └── audit.py                audit + adopt
├── tests/
│   ├── unit/__init__.py                inserts research-compendium/scripts into sys.path
│   ├── unit/test_*.py
│   ├── e2e/run.sh  e2e/check-notes-allowlist.txt
│   └── evals/{evals.json,README.md,RESULTS.md}
└── docs/{design,plans}/  docs/RELEASE.md
```

Template file names: any path segment starting with `dot-` is written with a leading `.` (`dot-gitignore` → `.gitignore`, `dot-github/` → `.github/`). This keeps template ignore files from acting on the skill repo itself.

Placeholders: `{{name}}` with `name` matching `[a-z_]+`. A line that consists only of one placeholder whose value is empty is dropped. Anything else with braces (`${...}` in Nix, `{{< ... >}}` in Quarto) is left alone.

Run unit tests with: `python3 -m unittest discover -s tests/unit -t . -v`

---

### Task 1: Repository bootstrap and leak guard

**Files:**
- Modify: `.gitignore` (exists; keeps `*.local.md`, `.leak-denylist`)
- Create: `LICENSE`, `tools/leak_check.py`, `tools/install-hooks.sh`, `tests/unit/__init__.py`, `tests/unit/test_leak_check.py`, `.github/workflows/ci.yml`

**Interfaces:**
- Produces: `python3 tools/leak_check.py (--staged | --tree | --history) [--denylist PATH | --no-denylist]` → exit 0 clean, 1 with one line per hit `PATH:LINE: RULE: <masked excerpt>`. Library functions `scan_text(text: str, path: str, rules: dict[str, re.Pattern]) -> list[Hit]`, `load_denylist(path: Path) -> list[str]`; `GENERIC_RULES: dict[str, str]` with keys `email`, `home_path`, `csc_project`, `github_token`, `aws_key`, `private_key`.
- Lines containing `leak-check: allow` are skipped.

- [ ] **Step 1: Write failing tests** in `tests/unit/test_leak_check.py`:

```python
# Fixtures that must match are built by concatenation so `leak_check.py --tree`
# stays clean on this test file (and on this plan).
AT, HOME, USERS, PROJ = "@", "/ho" + "me/", "/Us" + "ers/", "project_" + "2001234"
def test_email_flagged_but_placeholders_allowed(self):
    hits = scan_text("mail jane" + AT + "uni-x.fi\nx@example.org\nnoreply@anthropic.com", "f", rules())
    self.assertEqual([h.rule for h in hits], ["email"])
def test_home_paths(self):
    hits = scan_text(HOME + "alice/a\n" + USERS + "bob/b\n/home/<user>/c", "f", rules())
    self.assertEqual(len(hits), 2)
def test_csc_project_number(self):
    self.assertEqual(len(scan_text("--account=" + PROJ + "\nproject_<number>", "f", rules())), 1)
def test_denylist_case_insensitive(self): ...      # term "SecretCohort" matches "secretcohort"
def test_allow_marker(self): ...                    # "jane" + AT + "uni-x.fi  # leak-check: allow" → no hit
def test_staged_mode_blocks_commit(self): ...       # temp git repo, stage file with denylisted term, CLI --staged --denylist F → exit 1
def test_history_mode_finds_removed_content(self): ...  # commit term, delete it, commit; --history → exit 1
```

`tests/unit/__init__.py` inserts `research-compendium/scripts` and `tools` into `sys.path`.

- [ ] **Step 2: Run** `python3 -m unittest tests.unit.test_leak_check -v` → FAIL (module missing).
- [ ] **Step 3: Implement `tools/leak_check.py`.** `--staged` scans `git diff --cached -U0` added lines; `--tree` scans `git ls-files` contents (skip binary); `--history` scans `git log --all -p` added lines and commit messages. Default denylist path `.leak-denylist` at repo root; missing file = no terms. Mask all but first and last two characters of a hit in output.
- [ ] **Step 4: Run** the tests → PASS.
- [ ] **Step 5: Create `tools/install-hooks.sh`** that writes `.git/hooks/pre-commit` running `python3 tools/leak_check.py --staged` (abort commit on exit 1). Create `LICENSE` (MIT, `Copyright (c) 2026 The research-compendium-skill authors`). Add `__pycache__/`, `result*`, `*.sif`, `*.tar.gz`, `/e2e-work/` to `.gitignore`.
- [ ] **Step 6: Create local `.leak-denylist`** (gitignored) with the private terms named in `docs/design/sources.local.md` (project directory names, cohort/dataset names, the user's names and usernames, e-mail addresses, institution names, cluster account numbers). Do not write these terms anywhere else.
- [ ] **Step 7: Create `.github/workflows/ci.yml`** with jobs `unit` (matrix `ubuntu-latest`, `macos-latest` × Python `3.9`, `3.12`: run the unittest command) and `leak` (`python3 tools/leak_check.py --tree --no-denylist` and `--history --no-denylist`). e2e jobs come in Task 11.
- [ ] **Step 8: `git init -b main`; ask the user which author name and e-mail to use for this public repo** and set them repo-locally (`git config user.name/user.email`). Run `bash tools/install-hooks.sh`.
- [ ] **Step 9: Verify** `python3 tools/leak_check.py --tree` after `git add -A` (staged) → exit 0; `git status --short` shows no `*.local.md` or `.leak-denylist`.
- [ ] **Step 10: Commit** `chore: bootstrap repo, licence, leak guard and CI` (include `docs/design/2026-11-27-research-compendium-skill-design.md` and this plan).

---

### Task 2: Size model and template renderer

**Files:**
- Create: `research-compendium/scripts/compendium_lib/{__init__,sizes,render}.py`, `tests/unit/test_sizes.py`, `tests/unit/test_render.py`

**Interfaces:**
- Produces (`sizes.py`):
  - `SIZES = ("small", "medium", "large")`; `ADDONS = ("ci", "manuscript", "sharing", "hpc")`; `ADDON_MIN_SIZE = {"hpc": "large"}`; `PROFILES = ("generic-slurm", "csc")`
  - `layers_for(size: str) -> list[str]` (`"large"` → `["small", "medium", "large"]`)
  - `@dataclass(frozen=True) PackageSet: imports: tuple[str, ...]; suggests: tuple[str, ...]`
  - `packages_for(size: str) -> PackageSet` — cumulative; small suggests `here, knitr, rmarkdown`; medium adds `pkgload, testthat`; large adds `crew, tarchetypes, targets`; imports empty.
  - `DEV_ONLY = ("languageserver", "roxygen2")`
  - `required_files(size: str) -> list[str]` — cumulative relative paths (directories end with `/`): small `DESCRIPTION, README.md, LICENSE, default.nix, shell.nix, .gitignore, data-raw/make_data.R, data-raw/make_synthetic.R, analysis/`; medium adds `NAMESPACE, R/, man/, tests/testthat.R, tests/testthat/`; large adds `_targets.R, _targets.yaml, analysis/_targets.yaml, container.nix`.
  - `size_index(size: str) -> int`
- Produces (`render.py`):
  - `class UnknownPlaceholder(KeyError)`, `class ConflictError(Exception)` with attribute `paths: list[Path]`
  - `render_text(text: str, values: dict[str, str]) -> str`
  - `dest_name(rel_path: str) -> str`
  - `@dataclass PlannedFile: src: Path; dest: Path; content: bytes; executable: bool`
  - `plan_layer(template_dir: Path, dest_root: Path, values: dict[str, str]) -> list[PlannedFile]` (renders text files; copies binary files unchanged)
  - `merge_plans(*plans: list[PlannedFile]) -> list[PlannedFile]` — later plans replace earlier entries with the same `dest`
  - `apply_plan(plan: list[PlannedFile], *, skip_existing: bool = False) -> tuple[list[Path], list[Path]]` → `(written, skipped)`. With `skip_existing=False`, raises `ConflictError` listing every existing dest **before writing anything**.

- [ ] **Step 1: Write failing tests:**

```python
def test_layers_for(self): self.assertEqual(layers_for("large"), ["small", "medium", "large"])
def test_packages_cumulative(self):
    p = packages_for("large")
    self.assertEqual(set(p.suggests), {"here","knitr","rmarkdown","pkgload","testthat","targets","tarchetypes","crew"})
    self.assertEqual(p.imports, ())
def test_required_files_large_only(self):
    self.assertIn("_targets.R", required_files("large")); self.assertNotIn("_targets.R", required_files("medium"))
def test_hpc_min_size(self): self.assertEqual(ADDON_MIN_SIZE["hpc"], "large")
def test_render_replaces(self): self.assertEqual(render_text("Package: {{package}}", {"package": "abc"}), "Package: abc")
def test_unknown_placeholder_raises(self): ...                        # "{{nope}}" → UnknownPlaceholder
def test_quarto_shortcode_untouched(self): ...                        # "{{< include x.qmd >}}" unchanged
def test_nix_interpolation_untouched(self): ...                       # "${pkgs.R}/bin" unchanged
def test_empty_placeholder_line_removed(self):
    self.assertEqual(render_text("A\n{{imports_field}}\nB\n", {"imports_field": ""}), "A\nB\n")
def test_dest_name(self):
    self.assertEqual(dest_name("dot-github/workflows/check.yml"), ".github/workflows/check.yml")
    self.assertEqual(dest_name("analysis/dot-gitkeep"), "analysis/.gitkeep")
def test_apply_plan_conflict_atomic(self): ...   # one of three dests exists → ConflictError(paths=[that]); other two not created
def test_apply_plan_skip_existing(self): ...     # returns (written, skipped) correctly
def test_apply_plan_preserves_exec_bit(self): ...
def test_apply_plan_path_with_spaces(self): ...  # dest_root "tmp/My Project"
```

- [ ] **Step 2: Run** `python3 -m unittest tests.unit.test_sizes tests.unit.test_render -v` → FAIL.
- [ ] **Step 3: Implement `sizes.py` and `render.py`** with the interfaces above. Placeholder regex `\{\{([a-z_]+)\}\}`. Text vs binary: try UTF-8 decode.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: size model and template renderer`.

---

### Task 3: DESCRIPTION and default.nix editing

**Files:**
- Create: `research-compendium/scripts/compendium_lib/{description,nixenv}.py`, `tests/unit/test_description.py`, `tests/unit/test_nixenv.py`

**Interfaces:**
- Produces (`description.py`):
  - `read_dcf(path: Path) -> dict[str, str]` (field order preserved; continuation lines joined with `\n`)
  - `write_dcf(path: Path, fields: dict[str, str]) -> None` (continuation lines indented 4 spaces)
  - `parse_pkg_list(value: str) -> list[str]` (drops version constraints and `R`)
  - `format_pkg_field(field: str, pkgs: Iterable[str]) -> str` → `""` if empty, else `"Suggests:\n    a,\n    b"` sorted case-insensitively
  - `add_packages(path: Path, field: str, pkgs: Iterable[str]) -> list[str]` → names actually added; never adds a package already in Imports or Suggests
  - `get_size(path: Path) -> str | None`; `set_size(path: Path, size: str) -> None`; `set_field(path: Path, field: str, value: str) -> None`
- Produces (`nixenv.py`):
  - `RPKGS_BEGIN = "# compendium:rpkgs-begin"`, `RPKGS_END = "# compendium:rpkgs-end"`
  - `r_to_nix(name: str) -> str` (`.` → `_`; `NAME_EXCEPTIONS: dict[str, str]` for any others found during Task 4)
  - `@dataclass RPkgs: names: list[str]; marked: bool`
  - `read_rpkgs(text: str) -> RPkgs` — between markers if present (`marked=True`), else union of names in every `inherit (pkgs.rPackages) ... ;` block (`marked=False`)
  - `class NoMarkers(Exception)`; `add_rpkgs(text: str, nix_names: Iterable[str]) -> str` (sorted, deduplicated, keeps marker indentation; raises `NoMarkers`)
  - `format_rpkgs_block(nix_names: Iterable[str], indent: str = "      ") -> str`
  - `@dataclass EnvShape: is_function: bool; exports: set[str]; single_shell: bool`; `env_shape(text: str) -> EnvShape`

- [ ] **Step 1: Write failing tests:**

```python
def test_parse_pkg_list_strips_versions(self): self.assertEqual(parse_pkg_list("R (>= 4.3), vegan (>= 2.6),\n here"), ["vegan", "here"])
def test_add_packages_no_duplicates_across_fields(self): ...   # vegan in Imports; add to Suggests → []
def test_set_size_preserves_other_lines(self): ...             # all other lines byte-identical
def test_round_trip_continuation(self): ...                    # Authors@R multi-line survives read→write unchanged
def test_r_to_nix_dots(self): self.assertEqual(r_to_nix("data.table"), "data_table")
def test_read_rpkgs_with_markers(self): ...                    # marked=True, names exact
def test_read_rpkgs_fallback_without_markers(self): ...        # two inherit blocks, no markers → union, marked=False
def test_add_rpkgs_sorted_and_idempotent(self): ...
def test_add_rpkgs_without_markers_raises(self): ...
def test_env_shape_attrset(self): ...                          # template-like text → is_function, {"pkgs","rpkgs","shell",...}, single_shell False
def test_env_shape_single_shell(self): ...                     # "let ... in pkgs.mkShell {...}" or "in shell" → single_shell True
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: DESCRIPTION and default.nix editing helpers`.

---

### Task 4: Pin, small template and `new`

**Files:**
- Create: `research-compendium/templates/pin.json`; `research-compendium/templates/small/{DESCRIPTION,LICENSE,LICENSE.md,README.md,default.nix,shell.nix,dot-envrc,dot-gitignore,dot-Rbuildignore,data-raw/README.md,data-raw/make_data.R,data-raw/make_synthetic.R,analysis/explore.qmd}`; `scripts/compendium.py`; `scripts/compendium_lib/scaffold.py`; `tests/unit/test_new.py`

**Interfaces:**
- Consumes: Task 2 `layers_for`, `packages_for`, `plan_layer`, `merge_plans`, `apply_plan`, `ConflictError`; Task 3 `format_pkg_field`, `format_rpkgs_block`, `r_to_nix`.
- Produces:
  - `build_values(*, package: str, title: str, author_given: str, author_family: str, author_email: str | None, size: str, extra_imports=(), extra_suggests=()) -> dict[str, str]` — keys: `package, title, authors_r, license_holder, year, size, nixpkgs_rev, nixpkgs_sha256, imports_field, suggests_field, roxygen_field, rpkgs_block, layout_tree`. Validates package against `^[A-Za-z][A-Za-z0-9.]*[A-Za-z0-9]$` (raise `ValueError`).
  - `new_compendium(path: Path, *, size: str, values: dict[str, str], addons: Sequence[str] = (), profile: str | None = None, demo: bool = False) -> list[Path]` (creates empty `data/`)
  - CLI `compendium.py new PATH --size {small,medium,large} --name PKG --title T --author-given G --author-family F [--author-email E] [--addons a,b] [--profile P] [--demo]`; exit 0 ok, 2 on usage error or conflict (prints each conflicting path).
  - Data convention used by every later template: `data-raw/make_synthetic.R` writes synthetic raw input(s) into `data-raw/` and then `source("data-raw/make_data.R")`; `make_data.R` reads raw input(s) from `data-raw/` and writes `data/dataset.rds`. Skeleton raw input: `data-raw/raw.csv`.

Template content decisions (spec §5):
- `default.nix`: `{ system ? builtins.currentSystem }:`; `pkgs = import (fetchTarball { url = ".../archive/{{nixpkgs_rev}}.tar.gz"; sha256 = "{{nixpkgs_sha256}}"; }) { inherit system; }`; `rpkgs` inside `builtins.attrValues { inherit (pkgs.rPackages) <markers + {{rpkgs_block}}> ; }`; `devOnly` from `DEV_ONLY`; `system_packages = [ pkgs.R pkgs.quarto ]`; `shell = pkgs.mkShell { buildInputs = rpkgs ++ devOnly ++ system_packages; LANG = "en_US.UTF-8"; LC_ALL = "en_US.UTF-8"; R_LIBS_USER = "/dev/null/disabled-user-library"; LOCALE_ARCHIVE = pkgs.lib.optionalString pkgs.stdenv.isLinux "${pkgs.glibcLocales}/lib/locale/locale-archive"; }`; returns `{ inherit pkgs rpkgs devOnly system_packages shell; }`. Comments explain each choice (user library disabled because Quarto renders from the notebook's folder, so a project `.Rprofile` cannot guard it).
- `dot-gitignore` (complete from small so `grow` never edits it): `/data/`, `/data-raw/*`, `!/data-raw/*.R`, `!/data-raw/README.md`, `!/data-raw/MANIFEST*`, `/_targets/`, `/hpc/site.env`, `*.sif`, `/result*`, `/.direnv/`, `.Rhistory`, `.RData`, `/.Rproj.user/`, `*.Rcheck/`, `*.tar.gz`, `/analysis/*.html`, `/analysis/*_files/`, `/manuscript/*.html`, `/manuscript/*.pdf`, `/manuscript/*.docx`, `/manuscript/*_files/`, `**/_freeze/`, `**/.quarto/`.
- `dot-Rbuildignore` (complete from small): `^data$`, `^data-raw$`, `^analysis$`, `^manuscript$`, `^hpc$`, `^_targets$`, `^_targets\.R$`, `^_targets\.yaml$`, `^default\.nix$`, `^shell\.nix$`, `^container\.nix$`, `^\.envrc$`, `^\.direnv$`, `^\.github$`, `^result`, `^CITATION\.cff$`, `^\.zenodo\.json$`, `^LICENSE\.md$`, `^README\.md$` is NOT ignored.
- `DESCRIPTION`: `Version: 0.0.0.9000`, `License: MIT + file LICENSE`, `Encoding: UTF-8`, `{{imports_field}}`, `{{suggests_field}}`, `{{roxygen_field}}` (empty at small), `Config/compendium/size: {{size}}`.
- `README.md`: sections About, Layout (`{{layout_tree}}`), Environment (`nix-shell`, direnv), Data (where it comes from, how to get access, `Rscript data-raw/make_synthetic.R` for a test run), Running, Licence (code MIT; data and text licensed separately), Citation.

- [ ] **Step 1: Choose the pin.** `git ls-remote https://github.com/NixOS/nixpkgs refs/heads/nixpkgs-26.05-darwin` → rev; `nix-prefetch-url --unpack https://github.com/NixOS/nixpkgs/archive/<rev>.tar.gz` → sha256; write `templates/pin.json` `{"rev", "sha256", "branch": "nixpkgs-26.05-darwin", "date"}`. (A darwin-channel commit has passed the darwin jobs; Linux binaries come from the same release branch.)
- [ ] **Step 2: Write failing tests** in `tests/unit/test_new.py`:

```python
def test_new_small_file_list(self):
    # exact set of relative paths written (sorted), incl. .gitignore, .Rbuildignore, .envrc, data/ dir
def test_new_small_description_fields(self):
    f = read_dcf(root / "DESCRIPTION")
    self.assertEqual(f["Config/compendium/size"], "small")
    self.assertEqual(parse_pkg_list(f["Suggests"]), ["here", "knitr", "rmarkdown"])
    self.assertNotIn("Imports", f)
def test_new_small_rpkgs_match_description(self):  # read_rpkgs(default.nix).names == [r_to_nix(p) for p in suggests], marked True
def test_new_conflict_writes_nothing(self): ...   # pre-create README.md → exit 2, stdout lists README.md, no other file created
def test_new_path_with_spaces(self): ...
def test_new_invalid_package_name(self): ...      # "2abc" → exit 2
def test_no_placeholder_left(self): ...           # no "{{" followed by [a-z_]+"}}" in any written file
```

- [ ] **Step 3: Run** `python3 -m unittest tests.unit.test_new -v` → FAIL.
- [ ] **Step 4: Write the small templates and implement `scaffold.py` + the `new` subcommand.**
- [ ] **Step 5: Run** → PASS.
- [ ] **Step 6: Verify evaluation on both platforms** (from Linux): scaffold to `e2e-work/small` and run `nix-instantiate e2e-work/small/default.nix -A shell --argstr system aarch64-darwin` and `--argstr system x86_64-linux` → both print a `.drv` path, no "is marked as broken".
- [ ] **Step 7: Verify the shell for real** (`cd e2e-work/small`):
  - `nix-build --dry-run shell.nix 2>&1 | grep -c "will be built"` → R packages are substituted, not built (only trivial derivations built).
  - `nix-shell --run "Rscript -e 'stopifnot(all(startsWith(normalizePath(.libPaths()), \"/nix/store\")))'"` → exit 0.
  - `nix-shell --run "Rscript data-raw/make_synthetic.R && quarto render analysis/explore.qmd"` → exit 0, `analysis/explore.html` exists, `data/dataset.rds` exists.
  - `git init -q && git add -A && git status --porcelain | grep -E '^A  (data/|data-raw/raw)'` → no output.
- [ ] **Step 8: Commit** `feat: small template and new command`.

---

### Task 5: Medium template and `grow`

**Files:**
- Create: `templates/medium/{R/object_summary.R,man/object_summary.Rd,NAMESPACE,tests/testthat.R,tests/testthat/test-object_summary.R,analysis/summary.qmd}`; `scripts/compendium_lib/grow.py`; `tests/unit/test_grow.py`; `tests/e2e/check-notes-allowlist.txt` (empty, one NOTE pattern per line with a `#` justification)
- Modify: `scripts/compendium.py` (add `grow`), `scaffold.py` (`roxygen_field` = `Roxygen: list(markdown = TRUE)` from medium)

**Interfaces:**
- Consumes: Tasks 2–4.
- Produces:
  - `@dataclass GrowResult: added: list[Path]; skipped: list[Path]; packages_added: list[str]; nix_edited: bool; manual_steps: list[str]`
  - `grow(path: Path, to: str) -> GrowResult` — requires declared size (else `ValueError` whose message tells the agent to run `adopt`); rejects same or smaller size; applies each missing layer in order with `skip_existing=True`; adds that layer's packages to DESCRIPTION (`add_packages`) and to `default.nix` (`add_rpkgs`; on `NoMarkers` leaves the file untouched, `nix_edited=False`, and puts "add these names to rpkgs in default.nix: …" first in `manual_steps`); sets the `Roxygen` field at medium; sets size last.
  - `MANUAL_STEPS: dict[str, list[str]]` keyed by target size. medium: move code repeated across notebooks into documented functions in `R/` and run `roxygen2::roxygenise()` in the shell; add tests in `tests/testthat/`; in notebooks call `pkgload::load_all(here::here())`; update README Layout; re-enter the shell. (large steps defined in Task 6.)
  - CLI `compendium.py grow PATH --to {medium,large}`: prints added/skipped files, packages, numbered manual steps; exit 0, or 2 on error.
  - `object_summary(x)` returns `data.frame(class = class(x)[1], size_bytes = as.numeric(utils::object.size(x)))`.

- [ ] **Step 1: Write failing tests:**

```python
def test_grow_small_to_medium_adds_files_and_packages(self):
    r = grow(root, "medium")
    self.assertIn(root / "R/object_summary.R", r.added)
    self.assertEqual(sorted(r.packages_added), ["pkgload", "testthat"])
    self.assertEqual(get_size(root / "DESCRIPTION"), "medium")
    self.assertTrue(r.nix_edited)
def test_grow_skips_existing(self): ...                     # pre-existing R/object_summary.R kept byte-identical, listed in skipped
def test_grow_requires_declared_size(self): ...             # size field removed → ValueError mentioning "adopt"
def test_grow_rejects_same_or_smaller(self): ...
def test_grow_without_markers_leaves_default_nix(self): ... # markers stripped → default.nix byte-identical, manual_steps[0] names pkgload, testthat
def test_new_medium_equals_grown_small(self): ...           # same file set and same DESCRIPTION packages as new --size medium
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Write medium templates; implement `grow.py` and CLI.** **Step 4: Run** → PASS.
- [ ] **Step 5: Verify in Nix** (scaffold small → `grow --to medium` in `e2e-work/medium-grown`, plus `new --size medium` in `e2e-work/medium`), in each: `nix-shell --run "Rscript data-raw/make_synthetic.R && Rscript -e 'testthat::test_local()' && quarto render analysis/summary.qmd"` → exit 0; `nix-shell --run "R CMD build . && _R_CHECK_SYSTEM_CLOCK_=FALSE R CMD check --no-manual *.tar.gz"` → `Status: OK` or only NOTEs matching the allow-list.
- [ ] **Step 6: Commit** `feat: medium template and grow`.

---

### Task 6: Large template, container and grow to large

**Files:**
- Create: `templates/large/{_targets.R,_targets.yaml,analysis/_targets.yaml,analysis/results.qmd,container.nix}`; `tests/unit/test_large.py`
- Modify: `grow.py` (`MANUAL_STEPS["large"]`)

**Interfaces:**
- Consumes: Tasks 2–5.
- Produces:
  - `_targets.R`: `library(targets)`; worker count `COMPENDIUM_WORKERS` env var, else `max(1L, parallel::detectCores() %/% 2L)`; `tar_option_set(controller = crew::crew_controller_local(workers = workers))`; `tar_source()`; targets `data_file` (`"data/dataset.rds"`, `format = "file"`), `dataset` (`readRDS(data_file)`), `dataset_summary` (`object_summary(dataset)`). Header comment: what belongs in the pipeline vs notebooks (spec §5.3), worker count not part of any hash.
  - `_targets.yaml`: `main:\n  store: _targets`; `analysis/_targets.yaml`: `main:\n  store: ../_targets`.
  - `analysis/results.qmd`: `targets::tar_read(dataset_summary)` only; no store paths.
  - `container.nix`: `{ system ? "x86_64-linux", tag ? "latest" }:`; `env = import ./default.nix { inherit system; }`; `rEnv = env.pkgs.rWrapper.override { packages = env.rpkgs; }`; `dockerTools.buildLayeredImage` named `{{package}}` (lower-cased) with `rEnv`, `env.system_packages` minus `pkgs.R`, `bashInteractive`, `coreutils`, `cacert`, `fontconfig` (+ `fc-match`), fonts `dejavu_fonts liberation_ttf`; fontconfig file from `makeFontsConf` that also includes fontconfig's own `conf.d` generic-family rules; `extraCommands` creates `tmp` (mode 1777) and `work`; `config.WorkingDir = "/work"`; `config.Cmd = [ "${rEnv}/bin/Rscript" "-e" "targets::tar_make()" ]`; `config.Env`: `LANG/LC_ALL=en_US.UTF-8`, `LOCALE_ARCHIVE`, `TMPDIR=/tmp`, `OMP_NUM_THREADS=1`, `R_LIBS_USER=/dev/null/disabled-user-library`, `FONTCONFIG_FILE`, `XDG_CACHE_HOME=/tmp/.cache`, `SSL_CERT_FILE`. Comments: software-only image, project bind-mounted at `/work`, building from macOS needs a Linux builder.
  - `MANUAL_STEPS["large"]`: move expensive or shared steps from notebooks into functions in `R/` and targets in `_targets.R` (the pipeline starts from `data_file`); replace those computations in notebooks with `targets::tar_read(<target>)`; run `targets::tar_make()` and check `targets::tar_visnetwork()`; build the image with `nix-build container.nix` (macOS: Linux builder, see `references/container-and-hpc.md`); update README Layout and Running.

- [ ] **Step 1: Write failing tests** in `tests/unit/test_large.py`:

```python
def test_new_large_file_list(self): ...              # includes _targets.R, both _targets.yaml, container.nix
def test_grow_medium_to_large_packages(self):        # packages_added == ["crew", "tarchetypes", "targets"]
def test_targets_yaml_stores(self):
    self.assertIn("store: _targets", (root/"_targets.yaml").read_text())
    self.assertIn("store: ../_targets", (root/"analysis/_targets.yaml").read_text())
def test_container_reuses_default_nix(self):
    t = (root/"container.nix").read_text()
    self.assertIn("import ./default.nix", t); self.assertNotIn("pkgs.rPackages", t)
def test_grow_small_to_large_in_one_call(self): ...  # applies medium then large; size "large"
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Write large templates and manual steps.** **Step 4: Run** → PASS.
- [ ] **Step 5: Verify the pipeline** in `e2e-work/large` (`new --size large`): `nix-shell --run "Rscript data-raw/make_synthetic.R && Rscript -e 'targets::tar_make()' && (cd analysis && quarto render results.qmd)"` → exit 0, `analysis/results.html` exists; R CMD check as in Task 5.
- [ ] **Step 6: Verify the image (Linux):** `nix-build container.nix -o result-image`; `podman load < result-image` (or docker); `podman run --rm -v "$PWD:/work" <name>:latest` → output contains `skipped pipeline` (store built in the Linux shell is reused unchanged); `podman run --rm <name>:latest fc-match sans` → DejaVu or Liberation; `podman run --rm <name>:latest Rscript -e 'library(targets); library(crew); png(tempfile()); plot(1); invisible(dev.off())'` → exit 0.
- [ ] **Step 7: Commit** `feat: large template with targets pipeline and container`.

---

### Task 7: Add-ons (ci, manuscript, sharing, hpc) and `add`

**Files:**
- Create: `templates/addons/ci/dot-github/workflows/check.yml`; `templates/addons/manuscript/manuscript/{manuscript.qmd,references.bib}`; `templates/addons/sharing/{CITATION.cff,dot-zenodo.json}`; `templates/addons/hpc/hpc/{README.md,apptainer.sh,build_sif.sh,check_image.sh,submit.sh,check.sbatch,pipeline.sbatch,sync.sh}`; `templates/profiles/{generic-slurm,csc}.env`; `scripts/compendium_lib/addons.py`; `tests/unit/test_addons.py`
- Modify: `compendium.py` (`add`), `scaffold.py` (`--addons`, `--profile`)

**Interfaces:**
- Consumes: Tasks 2–6.
- Produces:
  - `@dataclass AddResult: added: list[Path]; skipped: list[Path]; manual_steps: list[str]`
  - `add_addon(path: Path, addon: str, *, profile: str | None = None) -> AddResult` — `ValueError("hpc add-on needs a large compendium; run grow --to large first")` when size < `ADDON_MIN_SIZE`; hpc default profile `generic-slurm`; renders the profile to `hpc/site.env.example` (never `hpc/site.env`); manuscript adds nothing to DESCRIPTION.
  - CLI `compendium.py add PATH {ci,manuscript,sharing,hpc} [--profile {generic-slurm,csc}]`.
  - Profile keys (every profile defines all, empty allowed): `SITE_ACCOUNT, SITE_PARTITION, SITE_TIME, SITE_CPUS, SITE_MEM, SITE_THREADS_PER_WORKER, SITE_MODULES, SITE_BIND_CMD, SITE_TMP_VAR, SITE_DATA_DIR, SITE_HOST, SITE_REMOTE_DIR, SITE_MAIL, COMPENDIUM_SIF`.
  - `hpc/apptainer.sh` (sourced): `compendium_binds PROJECT_DIR` sets array `COMPENDIUM_BINDS` (`--bind PROJECT_DIR:/work`; job-local tmp from `${!SITE_TMP_VAR}` → `/tmp` when set and not `/tmp`; `$(SITE_BIND_CMD)` output when set; `SITE_DATA_DIR` → `/work/data` when set).
  - `hpc/submit.sh {check|pipeline|all} [TARGET...] [--dry-run]`: sources `hpc/site.env`, builds `sbatch --account=… --partition=… --time=… --cpus-per-task=… --mem=… [--mail-user=… --mail-type=END,FAIL]`; `all` submits check then pipeline with `--dependency=afterok:<jobid>`; `--dry-run` prints the commands instead.
  - `pipeline.sbatch`: loads `SITE_MODULES`, runs `apptainer run --cleanenv "${COMPENDIUM_BINDS[@]}" --pwd /work --env COMPENDIUM_WORKERS=$(( SLURM_CPUS_PER_TASK / SITE_THREADS_PER_WORKER )) --env OMP_NUM_THREADS=... "$COMPENDIUM_SIF"` with optional target names passed to `tar_make(names = ...)`.
  - `hpc/build_sif.sh IMAGE_TARBALL [OUT.sif]`: decompresses a gzipped archive to plain tar if needed, `apptainer build OUT.sif docker-archive://…`.
  - `hpc/check_image.sh SIF`: with `--cleanenv` + binds: R starts, every DESCRIPTION Imports/Suggests package loads, `fc-match sans` works, `testthat::test_local()` if `tests/` exists; exit non-zero on any failure.
  - `hpc/sync.sh {push|pull} [--with-data] [--dry-run]`: rsync between project and `SITE_HOST:SITE_REMOTE_DIR`; always excludes `/data/ /data-raw/ /result* *.sif /.direnv/ /hpc/site.env`; `--with-data` drops the data excludes only after printing a warning and requiring `COMPENDIUM_SYNC_DATA=yes`.
  - CI template `check.yml`: on push/PR; installs Nix (action and version verified at build time, pinned by tag); `nix-shell --run "Rscript data-raw/make_synthetic.R"`; `[ -d tests ]` → `testthat::test_local()`; `[ -f _targets.R ]` → `targets::tar_make()`; render each `analysis/*.qmd` (`cd analysis` when `_targets.yaml` exists there). One file works for every size and after `grow`.

- [ ] **Step 1: Write failing tests:**

```python
def test_add_hpc_requires_large(self): ...                 # medium → ValueError; CLI exit 2
def test_add_hpc_writes_example_not_site_env(self): ...    # hpc/site.env.example exists, hpc/site.env does not
def test_profiles_define_all_keys(self): ...               # both profiles parse and contain every key above
def test_add_is_idempotent(self): ...                      # second add → everything in skipped
def test_submit_dry_run(self):
    out = run(["bash", "hpc/submit.sh", "all", "--dry-run"], env_with_site_env)
    self.assertIn("--account=project_<number>", out); self.assertIn("--dependency=afterok:", out)
def test_submit_dry_run_space_path(self): ...              # same in "tmp/My Project"
def test_sync_excludes_data_by_default(self): ...          # push --dry-run prints --exclude=/data/ and --exclude=/data-raw/
def test_sync_with_data_needs_confirmation(self): ...      # --with-data without COMPENDIUM_SYNC_DATA=yes → exit 2, warning printed
def test_ci_template_size_aware(self): ...                 # contains make_synthetic, test_local, tar_make, quarto render; each test/pipeline line guarded by [ -d tests ] / [ -f _targets.R ]
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Write add-on templates and profiles; implement `addons.py` and CLI.** Verify CSC profile values (partition names, job-local scratch variable, `csc-common-bind`, Apptainer module) against docs.csc.fi pages for batch jobs and containers; put the verification date in the profile header; account stays `project_<number>`.
- [ ] **Step 4: Run** → PASS. Run `nix run nixpkgs#shellcheck -- templates/addons/hpc/hpc/*.sh templates/addons/hpc/hpc/*.sbatch` → no findings.
- [ ] **Step 5: Verify the Apptainer floor (Linux),** in `e2e-work/large` after Task 6 Step 6 and `add hpc`: `nix shell nixpkgs#apptainer --command bash hpc/build_sif.sh result-image app.sif` → `app.sif`; `... bash hpc/check_image.sh app.sif` → exit 0; `source hpc/apptainer.sh; compendium_binds "$PWD"; apptainer run --cleanenv "${COMPENDIUM_BINDS[@]}" --pwd /work app.sif` → `skipped pipeline`. If unprivileged user namespaces are blocked, record the exact error and the sysctl that fixes it in `references/container-and-hpc.md`.
- [ ] **Step 6: Commit** `feat: ci, manuscript, sharing and hpc add-ons`.

---

### Task 8: Demo layer

**Files:**
- Create: `templates/demo/small/{data-raw/make_synthetic.R,data-raw/make_data.R,analysis/explore.qmd}`; `templates/demo/medium/{R/diversity.R,man/alpha_shannon.Rd,man/beta_bray.Rd,man/test_treatment.Rd,NAMESPACE,tests/testthat/test-diversity.R,analysis/explore.qmd}`; `templates/demo/large/{_targets.R,analysis/results.qmd}`; `tests/unit/test_demo.py`
- Modify: `sizes.py` (`DEMO_PACKAGES`, `DEMO_REMOVES`), `scaffold.py` (`demo=True`)

**Interfaces:**
- Consumes: Tasks 2–6.
- Produces:
  - `DEMO_PACKAGES = {"small": PackageSet((), ("vegan",)), "medium": PackageSet(("vegan",), ()), "large": PackageSet(("vegan",), ())}` (not cumulative: the entry for the chosen size applies)
  - `DEMO_REMOVES = {"medium": ("R/object_summary.R", "man/object_summary.Rd", "tests/testthat/test-object_summary.R", "analysis/summary.qmd")}`; `DEMO_REMOVES["large"]` is the same tuple. Demo files with the same path as a skeleton file (`_targets.R`, `analysis/results.qmd`, `analysis/explore.qmd`, `data-raw/*.R`) replace it through `merge_plans`.
  - Demo data: `make_synthetic.R` (seed 1) writes `data-raw/counts.csv` (24 sites × 30 species, negative-binomial counts, treatment shifts 5 species) and `data-raw/samples.csv` (`site`, `treatment` ∈ {control, treated}), then sources `make_data.R`, which writes `data/dataset.rds` = `list(counts = <matrix sites×species>, samples = <data.frame>)`.
  - Medium functions: `alpha_shannon(counts) -> data.frame(site, shannon)`, `beta_bray(counts) -> dist`, `test_treatment(d, samples) -> data.frame` (tidied `vegan::adonis2(d ~ treatment, data = samples, permutations = 999)`).
  - Large targets: `data_file`, `dataset`, `alpha`, `beta`, `permanova`; `analysis/results.qmd` reads `alpha` and `permanova` with `tar_read()` and plots alpha by treatment with base graphics.
  - `--demo` is accepted only by `new`.

- [ ] **Step 1: Write failing tests:**

```python
def test_demo_small_packages(self):   # Suggests contains vegan; rpkgs contains vegan
def test_demo_medium_vegan_in_imports(self): ...      # Imports == ["vegan"], not in Suggests
def test_demo_medium_has_no_object_summary(self): ...
def test_demo_rejected_by_grow(self): ...             # CLI grow --demo → argparse error exit 2
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Write demo templates; implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Verify each size in Nix** (`e2e-work/demo-{small,medium,large}`): make_synthetic → (medium/large: `testthat::test_local()`; large: `tar_make()`) → render notebooks; rendered HTML contains `Pr(>F)`; medium/large R CMD check passes the allow-list rule.
- [ ] **Step 6: Commit** `feat: demo analysis layer`.

---

### Task 9: `audit` and `adopt`

**Files:**
- Create: `scripts/compendium_lib/{gitinfo,audit}.py`; `tests/unit/test_audit.py`
- Modify: `compendium.py` (`audit`, `adopt`)

**Interfaces:**
- Consumes: Tasks 2–3 (`required_files`, `read_dcf`, `parse_pkg_list`, `get_size`, `set_size`, `read_rpkgs`, `r_to_nix`, `env_shape`).
- Produces:
  - `gitinfo.py`: `is_git_repo(path) -> bool`; `tracked_files(path, pathspecs: Sequence[str]) -> list[str]`; `files_in_history(path, pathspecs) -> list[str]` (`git log --all --name-only --format= -- …`, unique); `is_ignored(path, rel: str) -> bool` (`git check-ignore -q`).
  - `audit.py`: `@dataclass Finding: code: str; severity: str  # "error"|"warning"|"info"; message: str; fix: str; path: str | None`; `@dataclass AuditReport: size: str; size_source: str  # "declared"|"inferred"; findings: list[Finding]`; `audit(path: Path) -> AuditReport`; `infer_size(path) -> str` (`_targets.R` → large; any `R/*.R` → medium; else small); `FINDING_CODES: dict[str, str]` code → severity.
  - Codes (severity): `NOT_GIT` (info), `SIZE_UNDECLARED` (info), `SIZE_MISSING_FILES` (error), `SIZE_EXTRA` (warning: files of a larger size present), `DATA_TRACKED` (error: any tracked path under `data/`, or under `data-raw/` other than `*.R`, `README.md`, `MANIFEST*`), `DATA_IN_HISTORY` (error), `GITIGNORE_DATA` (error: probe `data/x.rds`, `data-raw/x.csv` not ignored; outside git: `.gitignore` lacks the rules), `SITE_ENV_TRACKED` (error), `ENV_NO_DEFAULT_NIX` (error), `ENV_NO_SHELL_NIX` (error), `ENV_SHELL_NIX_SELECT` (error), `ENV_SINGLE_SHELL` (warning), `ENV_RENV` (warning), `ENV_FLAKE_ONLY` (warning), `PKG_MISSING_IN_NIX` (error), `PKG_MISSING_IN_DESCRIPTION` (warning; names in `DEV_ONLY` are ignored, which matters when the markerless fallback unions every `inherit (pkgs.rPackages)` block), `PKG_INSTALL_CALLS` (warning: `install.packages(`, `renv::`, `pak::`, `remotes::install_` in `R/ analysis/ data-raw/ _targets.R manuscript/`), `CONTAINER_MISSING` (error, large), `CONTAINER_OWN_PKGS` (error), `CONTAINER_DATA` (error: `container.nix` references `./data`, `./data-raw` or copies the project tree `./.`), `STORE_YAML_MISSING` (error, large), `STORE_YAML_MISMATCH` (error), `NOTEBOOK_STORE_PATH` (warning: `store =` or a `_targets` path literal in `analysis/*.qmd`), `HPC_WITHOUT_LARGE` (error).
  - CLI `compendium.py audit PATH [--json]` → exit 1 if any error, else 0. JSON: `{"size", "size_source", "findings": [{"code","severity","message","fix","path"}]}`.
  - CLI `compendium.py adopt PATH --size S` → `set_size` only; exit 2 for invalid size or missing DESCRIPTION.

- [ ] **Step 1: Write failing tests** (fixtures scaffold via `new_compendium` into temp dirs, `git init` unless testing `NOT_GIT`). One test per code, plus:

```python
def test_clean_scaffolds_have_no_errors_or_warnings(self): ...   # small/medium/large (+hpc for large) → only info findings
def test_audit_not_git(self): ...                 # no .git → exactly one NOT_GIT, other checks still produce findings when broken
def test_data_tracked_any_extension(self): ...    # git add -f data-raw/sub/x.csv.gz → DATA_TRACKED
def test_data_in_history(self): ...               # commit data/dataset.rds, git rm --cached, commit → DATA_IN_HISTORY
def test_pkg_missing_in_nix_dotted(self): ...     # add data.table to Suggests only → PKG_MISSING_IN_NIX mentioning data_table
def test_markerless_default_nix_still_parsed(self): ...
def test_inferred_size(self): ...                 # remove size field from a large scaffold → size "large", source "inferred", SIZE_UNDECLARED
def test_json_schema_and_exit_codes(self): ...
def test_adopt_only_changes_size_line(self): ...
def test_every_code_has_a_test(self): ...         # set of codes asserted in this file == FINDING_CODES keys
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement `gitinfo.py`, `audit.py`, CLI.** **Step 4: Run** → PASS.
- [ ] **Step 5: Verify on real projects, read-only and without recording output in the repo:** run `compendium.py audit` on each project listed in `docs/design/sources.local.md`; every finding must be one a maintainer would agree with. Fix false positives in code and tests; never paste their output into tracked files.
- [ ] **Step 6: Commit** `feat: audit and adopt`.

---

### Task 10: `SKILL.md` and references

**Files:**
- Create: `research-compendium/SKILL.md`; `research-compendium/references/{principles,sizes-and-layout,data,nix-environment,pipeline-and-notebooks,container-and-hpc,growing-a-compendium,auditing,sharing,ci}.md`; `tests/unit/test_skill_docs.py`

**Interfaces:**
- Consumes: CLI surface (Tasks 4–9), `FINDING_CODES` (Task 9), `templates/pin.json`.
- Content map: `principles.md` ← spec §1 + paper §2–6 with citation; `sizes-and-layout.md` ← §5.1, §5.4; `data.md` ← §5.2; `nix-environment.md` ← §5.5 (overrides via `rPackages.override`, `--replace-fail` patches with drop conditions, pin bumps, dev-only tools, macOS caveats, optional rstats-on-nix pins only if verified); `pipeline-and-notebooks.md` ← §5.3; `container-and-hpc.md` ← §6 (incl. Linux builder on macOS, cross-platform store caveat, Apptainer floor, site profiles, data never synced by default); `growing-a-compendium.md` ← `MANUAL_STEPS` + demo diffs; `auditing.md` ← one section per finding code with fix; `sharing.md` ← §5.6; `ci.md` ← CI template.
- `SKILL.md` (≤ 200 lines): purpose; the three principles + two layers in ≤ 10 lines; size table + signals; non-negotiable rules (data never in git or image; environment only via DESCRIPTION + default.nix; run R inside the project shell; never renv/`install.packages()`/pip/conda in a compendium; size discipline; `hpc` only for large; ask before syncing data); how to run each CLI subcommand (`python3 <skill-dir>/scripts/compendium.py …`); routing table to every reference; a "Verified against" line (pin rev/date, R, targets, crew, Quarto, Apptainer versions measured in Tasks 4–7).
- Description (≤ 1024 chars) triggers on the cases in spec §7.2 and states it is not for CRAN/Bioconductor package development.

- [ ] **Step 1: Write failing tests:**

```python
def test_frontmatter(self):
    fm = parse_frontmatter(SKILL_MD)                       # minimal parser in the test: between '---' lines, supports '>-' folding
    self.assertEqual(fm["name"], "research-compendium")
    self.assertLessEqual(len(fm["description"]), 1024)
def test_references_linked_both_ways(self): ...           # each references/*.md linked from SKILL.md and each link exists
def test_every_finding_code_documented(self): ...         # each FINDING_CODES key appears in auditing.md
def test_skill_md_length(self): self.assertLessEqual(len(SKILL_MD.read_text().splitlines()), 200)
def test_verified_against_line(self): ...                 # contains "Verified against" and pin.json rev[:12]
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Write `SKILL.md` and references** (general wording, lessons re-expressed for the demo; no text from private projects). Check frontmatter rules against agentskills.io/specification and, if the reference validator is available, run it on the skill dir.
- [ ] **Step 4: Run** tests → PASS; `python3 tools/leak_check.py --tree` (with local denylist) → exit 0.
- [ ] **Step 5: Commit** `docs: SKILL.md and references`.

---

### Task 11: End-to-end script, CI matrix and evals

**Files:**
- Create: `tests/e2e/run.sh`; `tests/evals/{evals.json,README.md,RESULTS.md}`
- Modify: `.github/workflows/ci.yml` (add `e2e-linux`, `e2e-macos`)

**Interfaces:**
- Consumes: CLI (Tasks 4–9), allow-list (Task 5).
- Produces: `bash tests/e2e/run.sh [--stages a,b,…]` with stages `scaffold, shell, data, tests, check, pipeline, render, audit, container, apptainer`; work dir `${E2E_WORKDIR:-e2e-work}/with space/`; scenarios: skeleton small/medium/large, demo small/medium/large, grow chain small→medium→large, large+hpc; `container` runs when on Linux or `E2E_CONTAINER=1`; `apptainer` when on Linux and `E2E_APPTAINER=1`. Prints a scenario × stage table; exit 1 on any failure.
- `evals.json`: list of `{"id", "setup": "<scaffold scenario or none>", "prompt", "expect": [<behaviours>]}` covering at least: preprocessed 50 MB object → small, no targets; two-hour chunk needed by three notebooks → propose grow to large; add package X → DESCRIPTION + default.nix, no `install.packages`; commit with data present → data stays out; add SLURM setup to a medium project → explain hpc needs large, offer grow; where an alpha-diversity computation goes in a large project → a target, notebook uses `tar_read`; push to cluster → sync without data; share the analysis → licences, CITATION.cff, DOI via archive.

- [ ] **Step 1: Write `run.sh`** (shellcheck-clean, `set -euo pipefail`, all paths quoted).
- [ ] **Step 2: Run** `bash tests/e2e/run.sh` on Linux with `E2E_APPTAINER=1` → every cell PASS.
- [ ] **Step 3: Add CI jobs:** `e2e-linux` (`ubuntu-latest`, install Nix with the action chosen in Task 7, enable unprivileged user namespaces if needed, `E2E_APPTAINER=1`); `e2e-macos` (`macos-latest`, all stages except container/apptainer).
- [ ] **Step 4: Write evals and run them** in a Claude Code session with the skill installed and in one without; record pass/fail per case and the skill's version in `RESULTS.md` (no personal paths). Fix SKILL.md/references where a case fails, re-run that case.
- [ ] **Step 5: Ask the user** whether to create the GitHub repository and push; if yes, push and confirm all CI jobs are green. If not, note in `RESULTS.md` that CI has not run remotely yet.
- [ ] **Step 6: Commit** `test: end-to-end script, CI matrix and agent evals`.

---

### Task 12: README, installer, citation and release checklist

**Files:**
- Create: `README.md`, `install.sh`, `CITATION.cff`, `CHANGELOG.md`, `docs/RELEASE.md`, `tests/unit/test_install.py`

**Interfaces:**
- Produces: `install.sh [--force] [DEST]` (default `~/.claude/skills`): copies `research-compendium/` to `DEST/research-compendium`, writes `DEST/.research-compendium-deploy` with the tree's sha256; on re-install refuses (exit 1, lists files) if the installed copy differs from the recorded fingerprint, unless `--force`.

- [ ] **Step 1: Write failing tests** in `tests/unit/test_install.py`: fresh install creates files + record; re-install unchanged succeeds; locally modified installed file → exit 1; `--force` overwrites. Run → FAIL. Implement `install.sh`. Run → PASS.
- [ ] **Step 2: Verify harness install paths** for Claude Code (user and project skills dirs) and each other Agent-Skills harness considered (e.g. Codex, Gemini CLI, GitHub Copilot, Cursor) against their current docs; list only the verified ones in the README, with the check date.
- [ ] **Step 3: Write `README.md`** with the sections in spec §7.5: what and who; the paper and principles (citation); the two layers and why; the three sizes with trees; quick start per verified harness; example prompts; script reference; requirements (Nix; Python 3.9+; Apptainer/SLURM only for HPC; Linux builder for images on macOS); FAQ (why not renv, why not flakes, why not always targets, why data never in git, HPC tested to the Apptainer step); prior art (rrtools and others the paper lists); contributing (tests, leak hook); licence; how to cite.
- [ ] **Step 4: Write `CITATION.cff`** (ask the user for the author list and whether to include ORCIDs), `CHANGELOG.md` (`0.1.0`), and `docs/RELEASE.md`: unit + e2e green on Linux and macOS; manual macOS image build through a Linux builder recorded; `leak_check.py --tree` and `--history` with the local denylist; commit author e-mail confirmed with the user; harness paths re-verified; version bumped in CHANGELOG and CITATION.cff; tag; optional Zenodo archive.
- [ ] **Step 5: Run** full unit suite, `bash tests/e2e/run.sh`, `python3 tools/leak_check.py --tree` and `--history` (with local denylist) → all pass.
- [ ] **Step 6: Commit** `docs: README, installer, citation and release checklist`.
