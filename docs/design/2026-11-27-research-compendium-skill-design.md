# Design: `research-compendium` agent skill

Date: 2026-11-27
Status: approved by the author, 2026-11-27

## 1. Intent

Build an open-source agent skill that guides an AI coding agent (Claude Code
or any harness that loads Agent Skills) through **creating, working in,
growing, running and sharing research compendia** in R.

The foundation is Marwick, Boettiger & Mullen (2018), "Packaging Data
Analytical Work Reproducibly Using R (and Friends)", *The American
Statistician* 72(1):80–88, doi:10.1080/00031305.2017.1375986. Its three
principles (§2):

1. Organise files by the prevailing conventions of the community; for R,
   the R package layout.
2. Keep data, method and output clearly separate while expressing how they
   relate. Data is read-only; output is disposable and regenerable.
3. Specify the computational environment used for the original analysis.

The skill adds two layers that modernise the paper's own recommendations:

- **Nix for the environment** (replaces §5.5's Docker + packrat/checkpoint).
  One pinned `default.nix` gives the dev shell, and the *same* package set
  builds an OCI image for HPC, so the two cannot drift.
- **{targets} for heavy computation** (replaces §5.4's Make/remake/drake;
  targets is drake's successor). Used only when the project needs it.

Why: the author already works this way across several projects, but each
project solved the same problems slightly differently. The skill fixes one
improved practice, makes it teachable to agents, and makes it shareable with
a team and the public.

## 2. Audience and constraints

- **Public / team release.** General, not tied to the author's projects,
  institution, cluster account or research topics.
- **No leaks.** The repo, its templates, examples, tests and git history must
  contain no personal paths, e-mail addresses, cluster account or project
  numbers, project names, cohort or dataset names, or research findings.
  See §9.
- **Harness-agnostic.** Plain Agent Skills format: a directory with
  `SKILL.md` (YAML frontmatter `name`, `description`) plus `references/`,
  `templates/`, `scripts/`. No Claude-only features (hooks, slash commands,
  subagents) are required for the skill to work.
- **R-centred.** Python and system tools enter through the Nix environment
  (e.g. reticulate backends), not as a second pipeline system.
- **Plain Nix.** No flakes required; must work with `nix-shell` and direnv
  `use nix` on any Nix install, including HPC-adjacent workstations.
- **Platforms: Linux (x86_64) and macOS (Apple Silicon) are both fully
  supported**, including building the Linux container image from a Mac
  through a Linux builder. Templates must evaluate on both (Linux-only
  settings such as `LOCALE_ARCHIVE` guarded by platform; packages broken
  on one platform handled explicitly, not silently dropped).

## 3. Goals, non-goals, anti-goals

Goals

- An agent can scaffold a new compendium of a chosen size that builds its
  Nix shell, runs its tests, renders its notebooks and (large) runs its
  pipeline and builds its container, with no hand-fixing.
- An agent working inside an existing compendium puts new code, data and
  computation in the right place for that size, and changes the environment
  the right way.
- An agent can grow a compendium one size up without breaking it.
- An agent can audit an existing project against the size it declares and
  report concrete, fixable gaps (this is how existing projects get revised).
- An agent can build the OCI image of a large compendium, and, with the
  `hpc` add-on, prepare it for a cluster (Apptainer, SLURM) using a site
  profile rather than hard-coded values. The Apptainer image is the common
  floor across very different HPC setups and is what the skill tests.
- An agent can prepare a compendium for sharing: licences, citation
  metadata, archived DOI (paper §6).
- A robust `README.md` for the skill repo.

Non-goals

- General {targets} API tutoring (point to the targets manual).
- General Nix tutoring, nixpkgs packaging beyond what a compendium needs.
- R package development for CRAN/Bioconductor (compendia are not CRAN
  packages; paper §6 explains why).
- Languages other than R as the primary analysis language.
- Workflow managers other than {targets}; container runtimes other than
  Apptainer/Singularity (HPC) and Docker/Podman (local).
- Migrating the author's own projects (that is a later use of the audit).

Anti-goals (failure even if it "works")

- Pushing targets, containers or HPC scripts onto projects that do not need
  them. Size discipline is the point.
- Any data file ending up in git or inside a container image.
- Two package lists (shell vs container, or DESCRIPTION vs Nix) that can
  silently drift.
- Advice that mixes environment managers (renv, `install.packages()`,
  `pip install`, conda) into a Nix compendium.
- Templates that only work on the author's machine or cluster.
- A `SKILL.md` so long that agents skim it; detail belongs in `references/`.

## 4. Approaches considered and chosen

### 4.1 Compendium sizes (chosen: the paper's three sizes, adapted)

| Option | Trade-off | |
|---|---|---|
| Always full stack | Consistent, but small projects carry unused pipeline/HPC files and targets maintenance overhead | rejected |
| **Paper's small / medium / large** | Faithful to the paper; targets only where computation warrants it. Cost: growing a size is a migration, so the skill must cover it | **chosen** |
| Fixed core (always targets) + add-ons | Keeps one rule everywhere, but forces targets overhead on small projects and projects whose data object is already preprocessed | rejected by author |

### 4.2 Skill structure (chosen: one skill with topic references)

| Option | Trade-off | |
|---|---|---|
| **One skill, `references/` + `templates/` + `scripts/`** | One install, one trigger, shared templates/scripts in one place, progressive disclosure | **chosen** |
| Orchestrator + 4–5 subskills | Narrower triggers, but shared templates/scripts must be duplicated or cross-linked; partial installs break | rejected |
| Claude Code plugin (hooks, commands) | Enforcement via hooks, but Claude-only | rejected |

### 4.3 Nix environment form (chosen: hand-written attribute-set `default.nix`)

| Option | Trade-off | |
|---|---|---|
| **Hand-written `default.nix` returning `{ pkgs, rpkgs, system_packages, shell, ... }`; `shell.nix` = `(import ./default.nix).shell`; `container.nix` imports the same set** | Plain Nix, single source of truth for shell and image; drift with DESCRIPTION caught by the audit script | **chosen** |
| rix-generated `default.nix` | Familiar to R users, but its output is a single shell derivation; container reuse needs hand edits that regeneration overwrites | rejected (may be mentioned as a way to pick a pin) |
| Flake (`devShells`, `packages.container`, `flake.lock`) | Proper lock file, but requires flakes enabled; excludes many HPC users and adds learning load | rejected |

### 4.4 Further decisions by the author

- Large = targets + `container.nix`; `hpc/` is an add-on for large
  compendia only (a laptop project with a pipeline carries no cluster files).
- HPC is tested up to the Apptainer step; HPC needs vary too much between
  users for the skill to test SLURM queues. Apptainer is the common floor.
- macOS is fully supported, container builds included, because users'
  Macs are powerful and common.

## 5. The compendium model the skill teaches

### 5.1 Layout by size

Every size has a pinned Nix environment, `data-raw/` and `data/`.

```
SMALL: analysis-ready data object, analysis in notebooks
<compendium>/
├── DESCRIPTION          metadata; Imports = packages R/ code uses;
│                        Suggests = packages used only by tests,
│                        notebooks or the pipeline;
│                        Config/compendium/size: small
├── README.md            what, how to run, how to obtain the data
├── LICENSE(.md)         code licence (data/text licensed separately, §5.6)
├── default.nix          pinned nixpkgs; exports pkgs, rpkgs, system_packages, shell
├── shell.nix            (import ./default.nix).shell
├── .envrc               optional: `use nix`
├── .gitignore           data never tracked (§5.2)
├── data-raw/            raw inputs (ignored) + committed script(s) that build data/
├── data/                analysis-ready object(s); ignored; read-only by convention
└── analysis/*.qmd       Quarto notebooks; compute directly from data/

MEDIUM: + code reused across notebooks
├── R/  man/  NAMESPACE  functions, roxygen-documented; notebooks use pkgload::load_all()
├── tests/testthat/      tests for R/ functions (earlier than the paper, see §8)
└── .Rbuildignore        analysis/, data-raw/, Nix files etc.

LARGE: + heavy computation
├── _targets.R           shared heavy steps: preprocessing, distances,
│                        diversity, model fits; tar_source() for R/
├── _targets.yaml        store: _targets (root)
├── analysis/_targets.yaml   store: ../_targets  → plain tar_read() in notebooks
└── container.nix        OCI image from the same default.nix (software only);
                         runs with Docker/Podman, converts to Apptainer,
                         archivable with a release

ADD-ON, large only: hpc/
└── hpc/                 Apptainer bind helper, image check script, SLURM
    │                    job scripts, sync scripts, driven by a site profile
    └── site.env.example (real site.env is gitignored)

OPTIONAL at any size: CI (.github/workflows), manuscript/ (Quarto),
sharing metadata (CITATION.cff, .zenodo.json).
```

### 5.2 Data rules (all sizes)

- `data-raw/` holds raw inputs and the script(s) that turn them into the
  analysis-ready object(s) in `data/`.
- **No data file is ever tracked by git, raw or derived.** Only scripts (and
  optionally a README and a checksum manifest of the raw inputs) are
  committed. `.gitignore` template: ignore `data/`, ignore `data-raw/*`
  except `*.R`, `README.md`, `MANIFEST*`.
- Data is never baked into a container image; the project tree is
  bind-mounted at run time.
- The README's Data section says where the data comes from and how to get
  access.
- A synthetic or sample dataset (paper §4 suggests a small sample) is also
  produced by a committed, seeded script, never committed itself. It lets
  CI and new users run the code without access to the real data.

### 5.3 Where computation lives

- Small: notebooks compute directly from `data/`.
- Medium: notebooks call `R/` functions; nothing expensive is recomputed in
  several notebooks. If something is expensive and shared, that is a signal
  to grow to large.
- Large: the pipeline starts from the object(s) in `data/`, tracked as file
  targets (`format = "file"`). The `data-raw/` script stays the constructor
  (raw files → analysis-ready object) at every size and is run by hand, not
  by the pipeline, so raw files never need to exist where the pipeline runs.
  "Preprocessing" in the pipeline means everything after construction
  (filtering, normalisation, agglomeration, transformation), plus every
  shared or expensive step (distances, alpha diversity, ordinations, model
  fits). Notebooks in
  `analysis/` are **consumers**: targeted downstream analyses and one-off
  tests that read the store via `analysis/_targets.yaml` and plain
  `tar_read()`. They are rendered by hand, outside the pipeline. A notebook
  becomes a `tar_quarto()` target only when it is a deliverable that must
  rebuild with its inputs. Hand-rolled store-path detection in notebooks is
  an anti-pattern the audit flags.
- Targets name what they are (nouns), each target returns one thing, and
  analysis targets return tidy data frames whose identity lives in the
  target name (for branched/mapped targets, keys appended to the stem).

### 5.4 Signals for choosing or growing a size

- Small → medium: the same code appears in two or more notebooks; a
  function needs a test.
- Medium → large: steps that take long enough that rerunning them in
  notebooks hurts; many model fits or branches over inputs; need for HPC;
  several notebooks depend on the same expensive result.
- Stay small/medium when the data object arrives largely preprocessed and
  the computation fits a laptop.

### 5.5 Environment rules

- The environment is changed only by editing `DESCRIPTION` (Imports or
  Suggests) **and** `default.nix` (`rpkgs`), then re-entering the shell.
  Developer-only tools (language server, styler) sit in a separate `devOnly`
  list in `default.nix`, not in DESCRIPTION, and stay out of the image. Never
  `install.packages()`, renv, `pip install` or conda inside a compendium.
- `default.nix` pins nixpkgs by commit (tarball URL + hash recommended).
  Non-nixpkgs packages (GitHub, devel branches) and patches go through
  `rPackages.override { overrides = …; }` or an overlay so every dependent
  links the same copy; patches use `--replace-fail` so they break loudly
  when upstream changes, with a comment saying when to drop them.
- `container.nix` imports `default.nix` and never restates the package list.
- Bumping the pin is a deliberate, documented change (record date and
  reason); large compendia rebuild the image after any environment change.

### 5.6 Sharing (paper §6)

- Licences: code under an OSI licence (template default MIT); data, where
  shareable, CC0 or CC-BY in its deposit; text and figures CC-BY.
- Version control with git; archive a tagged release to a DOI-issuing
  repository (e.g. Zenodo via GitHub integration); `CITATION.cff` and
  `.zenodo.json` carry metadata.
- Large: optionally archive the built OCI image tarball alongside the
  release, the strongest long-term record of the environment.
- Rendered outputs, the targets store and Quarto `_freeze/` are not
  committed by default (output is disposable, and rendered output can
  contain individual-level data). Results are shared through the
  manuscript or release assets.

## 6. Container (large) and HPC (`hpc` add-on)

Software-only image, project bind-mounted. `container.nix` comes with every
large compendium; everything cluster-specific (bind helper, job scripts,
sync scripts, site profile) comes only with the `hpc` add-on, which
requires large. The skill encodes these lessons (all generalised from the
author's working setups):

- On macOS the image is built through a Linux builder (Linux `x86_64`
  target); `references/container-and-hpc.md` documents setting one up.
  The targets store can be copied between a macOS shell and the Linux
  image: package versions match, but builds differ, so floating-point
  results are not guaranteed bit-identical across platforms. The docs say
  so plainly; bit-identical reuse holds between a Linux shell and the image.

- `container.nix` builds a layered image (`dockerTools`) with an R wrapper
  whose site library holds exactly `rpkgs` from `default.nix`. The targets
  store is portable between the dev shell and the image because the package
  builds are identical.
- Image includes what a bare container lacks: fontconfig with explicit
  fonts and generic-family rules plus a writable cache dir; locale archive
  and `LANG`/`LC_*`; CA certificates; `TMPDIR=/tmp`.
- Thread discipline: `OMP_NUM_THREADS=1` by default; crew worker count comes
  from an environment variable (explicit, else derived from
  `SLURM_CPUS_PER_TASK`, else a local default), sized so
  workers × threads-per-worker = allocated cores. Worker count is not part
  of any target's hash.
- Apptainer: convert the docker-archive to `.sif`; always run with
  `--cleanenv` (host modules' `R_LIBS`/`LD_LIBRARY_PATH` must not leak in) and
  pass needed variables explicitly; bind the project at `/work`; bind the
  job-local scratch to `/tmp` when the site provides one; site-specific extra
  binds come from the profile. One shared bind helper is sourced by every
  job script so validation runs the image exactly as the pipeline does.
- Job pattern: a check job (image starts, packages load, test suite passes)
  then the pipeline job with `--dependency=afterok`. A pipeline job runs
  `tar_make()` (optionally named targets) on one node with local crew
  workers; a timed-out job loses only in-flight targets, so resubmitting
  resumes.
- Sync scripts move code + store to and from the cluster (rsync). **They
  never transfer `data/` or `data-raw/` by default** (a wrong default could
  copy individual-level data off, or onto, the wrong system). Data is placed
  on the cluster separately, following the data's own access rules; the
  site profile has an optional data-location variable that the shared bind
  helper mounts at `/work/data`. Copying data with the sync script needs an
  explicit opt-in flag and prints a warning.
- **Site profile.** `hpc/site.env` (gitignored; `site.env.example`
  committed) holds account, partition, default time/cores/memory, modules
  to load, scratch/tmp variables, extra bind command, remote host and
  directory, optional mail address. `#SBATCH` lines cannot read shell
  variables, so submission goes through a small wrapper that passes profile
  values as `sbatch` options (or the scaffold renders them; builder's call,
  §11). The skill ships a generic SLURM profile and a CSC (Finland) example
  profile with placeholder account values, verified against CSC's public
  documentation at build time.

## 7. The skill itself

### 7.1 Repository layout (proposed)

```
research-compendium-skill/          repo (name: my call, see §10)
├── README.md                       robust: see 7.5
├── LICENSE                         MIT (my call)
├── CITATION.cff
├── CHANGELOG.md
├── install.sh                      copies the skill dir to a target skills dir; fingerprinted like the author's existing deploy pattern
├── research-compendium/            THE SKILL (the only thing installed)
│   ├── SKILL.md
│   ├── references/
│   │   ├── principles.md           the paper, mapped to this skill
│   │   ├── sizes-and-layout.md     §5.1–5.4, file-by-file
│   │   ├── data.md                 §5.2, gitignore, synthetic data, manifests
│   │   ├── nix-environment.md      §5.5, default.nix anatomy, overrides, pin bumps, caches
│   │   ├── pipeline-and-notebooks.md  §5.3, targets conventions in a compendium
│   │   ├── container-and-hpc.md    §6
│   │   ├── growing-a-compendium.md small→medium→large, step by step
│   │   ├── auditing.md             what the audit checks, how to fix each finding
│   │   ├── sharing.md              §5.6
│   │   └── ci.md                   CI per size
│   ├── templates/                  small/, medium/, large/ overlays + addons/ (ci, manuscript, sharing) + hpc profiles
│   └── scripts/
│       ├── compendium.py           subcommands: new, grow, add, audit (stdlib only)
│       └── …
├── demo/                           NOT committed outputs; a script that scaffolds the demo at each size for tests
├── tests/                          script unit tests + end-to-end checks
└── docs/design/                    this document (private notes *.local.md gitignored)
```

### 7.2 `SKILL.md` (kept short; detail in references)

- Frontmatter `description` (≤1024 chars) that triggers on: starting a
  reproducible R analysis project, "research compendium", deciding where
  code/data/notebooks go, adding packages to a Nix analysis environment,
  moving heavy steps into targets, building the container, running on
  SLURM/HPC with Apptainer, preparing to share/archive/cite an analysis;
  and when the working directory looks like a compendium (DESCRIPTION with
  `Config/compendium/size`, or DESCRIPTION + `analysis/` + `default.nix`).
  It must not fire for ordinary CRAN/Bioconductor package development.
- Body: the three principles + two layers in a few lines; size table and
  signals; the non-negotiable rules (data never in git or image; environment
  only via DESCRIPTION + default.nix; run everything inside the project
  shell; size discipline); how to run the scripts; routing table to
  `references/`.

### 7.3 Templates

- Overlays: `small/` is complete; `medium/` and `large/` add/replace files
  on top. Templates are **skeletons**: one placeholder per slot (one
  data-raw script, one notebook, at medium one function + test, at large
  one target reading `data/`), with no domain code and no domain packages.
- A separate **demo layer** (`new --demo`, also used by the tests) fills the
  skeleton with a worked analysis at every size: synthetic ecological
  community counts → data object → Bray–Curtis distances, Shannon
  diversity, a PERMANOVA, a notebook. The same demo at each size doubles as
  the worked upgrade path. Demo uses CRAN packages only (e.g. vegan) to keep
  the closure small (my call).
- Placeholders for package name, title, author, licence; no personal
  defaults. The agent asks the user or reads `git config` *at run time*;
  nothing is baked into the repo.
- Every template file carries short comments explaining *why* (the setups
  this generalises were documented that way and it helped).

### 7.4 Scripts (`compendium.py`, Python 3 stdlib only)

Runs before any R environment exists, so no R dependency.

- `new <path> --size small|medium|large --name … [--addons ci,manuscript,sharing]`
  scaffolds; refuses to overwrite existing files.
- `grow <path> --to medium|large` adds the next size's files and prints the
  manual steps (move code into `R/`, move heavy steps into `_targets.R`,
  switch notebooks to the store) for the agent to carry out.
- `add <path> ci|manuscript|sharing|hpc [--profile generic-slurm|csc]`;
  `hpc` refuses unless the compendium is large.
- `adopt <path> --size …` writes `Config/compendium/size` into an existing
  project's DESCRIPTION (after the agent has confirmed the size with the
  user) and nothing else.
- `audit <path> [--json]` deterministic checks, each with a fix hint. When
  no size is declared it infers one from the files present and says so.
  Foreign or older environment layouts (`renv.lock`, flake-only, a
  rix-generated `default.nix` that returns a single shell, missing
  `shell.nix`) are detected by file presence/shape and reported as findings
  with a migration hint pointing to `references/auditing.md`; the audit does
  not parse flakes or renv lock files. Checks:
  declared (or inferred) size vs files present; any data file tracked by git
  (`git ls-files data data-raw` minus allowed scripts) or present in git
  history; `.gitignore` rules; `hpc/site.env` tracked; DESCRIPTION Imports ∪ Suggests vs
  `rpkgs` in `default.nix` (R→nixpkgs name mapping, e.g. `.`→`_`);
  `shell.nix` selects `.shell`; `container.nix` imports `default.nix` and has
  no own package list; large: both `_targets.yaml` files exist and point at
  the same store; notebooks that hand-roll store paths; renv/`install.packages`
  traces.

### 7.5 README.md for the repo

What it is and who it is for; the paper and its principles (with
citation); the two added layers and why; the three sizes with trees;
quick start for Claude Code and for other Agent-Skills harnesses (install
paths verified per harness at build time; only verified ones listed);
example prompts; what the scripts do; requirements (Nix; Python 3 for the
scripts; Apptainer/SLURM only for HPC); FAQ (why not renv, why not flakes,
why not always targets, why data is never in git); relation to rrtools and
other prior art; contributing; licence; how to cite.

## 8. Quality bar ("production ready")

- Unit tests for `compendium.py` (stdlib `unittest`): scaffold, grow,
  audit on fixture projects with known defects.
- End-to-end check (script + CI on the skill repo): scaffold the demo at
  each size in a temp dir; build the shell; run data-raw scripts (synthetic
  data); run tests (medium/large); `R CMD check --no-manual` for
  medium/large with no ERROR or WARNING, and NOTEs only from a short
  documented allow-list (my call); render notebooks; large: `tar_make()`, notebooks
  render from the store, `nix-build container.nix`, image smoke test
  (R starts, packages load, fonts resolve). Grow small→medium→large and
  re-run. Audit returns clean on every scaffold.
- Platform matrix: the above on Linux x86_64 and macOS (Apple Silicon) in
  CI. Building the Linux image from macOS needs a Linux builder; where CI
  runners cannot host one, that path is a documented manual release
  check on a Mac.
- **HPC is tested up to the Apptainer step**, the common floor across
  sites: convert the image to `.sif`, run the check script and a demo
  `tar_make()` inside it with `--cleanenv` and the shared bind helper.
  SLURM job scripts are checked with shellcheck and a dry-run mode that
  prints the `sbatch`/`apptainer` commands they would run. No real SLURM
  queue is exercised; the README says so.
- Agent-behaviour evals: a small set of prompts with expected behaviour
  (e.g. "start a compendium for a 50 MB preprocessed object" → small, no
  targets; "this notebook chunk takes two hours and three notebooks need
  it" → propose growing to large; "add package X" → DESCRIPTION +
  default.nix, no install.packages; "commit my work" with data in the tree
  → data stays out). Run with and without the skill.
- Leak guard: a script that scans the working tree and history for generic
  patterns (e-mail addresses, `/home/<user>`, cluster account-like IDs) in
  CI, plus a **gitignored local denylist** (project names, usernames) run as
  a local pre-commit hook. The denylist itself is never committed.
- Versions recorded in `SKILL.md` ("verified against nixpkgs commit …,
  R x.y, targets x.y, crew x.y, Apptainer x.y") and in CHANGELOG.

## 9. Privacy rules for building

- Lessons may be drawn from the author's existing projects, but no text,
  names, paths, comments, numbers or domain details are copied. Everything
  is re-expressed for the neutral demo.
- A local, gitignored file (`docs/design/sources.local.md`) maps lessons to
  the private projects for the builder's reference; it never enters git.
- No author identity in templates; the repo's own authorship metadata
  (CITATION.cff, LICENSE holder) is filled in by the author at release.

## 10. Calls made by the designer (author to check)

- Nix at every size; tests at medium (paper puts them at large) because
  shared functions silently affect every notebook.
- Notebooks in large stay outside the pipeline; `tar_quarto()` only for
  deliverables.
- Size recorded in DESCRIPTION as `Config/compendium/size`.
- Rendered outputs, the targets store and `_freeze/` gitignored by default.
- `hpc/site.env` gitignored; example committed.
- Ship a generic SLURM profile and a CSC example profile.
- Demo domain: synthetic ecological community data, CRAN-only packages.
- Repo name `research-compendium-skill`; skill name `research-compendium`;
  licence MIT; scripts in Python stdlib.
- `R CMD check` for medium/large scaffolds: no ERROR/WARNING, NOTEs only
  from an allow-list. Packages used only by tests, notebooks or the
  pipeline go in Suggests, so check does not flag unused Imports.
- Large pipelines start from `data/` as file targets; the `data-raw/`
  constructor is never part of the pipeline.
- Sync scripts never move data unless explicitly told to.
- Templates are empty skeletons; the demo is a separate `--demo` layer.
- Audit infers size when undeclared and flags foreign layouts without
  parsing them; `adopt` records a confirmed size.

## 11. Left to the builder

- How the Linux builder on macOS is set up and documented (verify current
  options for the supported Nix installers), and whether any CI runner can
  build the image on macOS.
- Exact nixpkgs pin for templates and tests (must have the demo's and
  skeleton's packages unbroken on both Linux and macOS); whether to document the
  rstats-on-nix pins/binary cache as an option (verify it exists and how it
  is configured).
- How `#SBATCH` values reach jobs (submit wrapper vs rendering at scaffold).
- Current Apptainer behaviour with gzipped docker-archives (older versions
  needed decompressing first); document what is verified.
- CI action choices and versions; Nix store caching in CI.
- Exact R→nixpkgs name mapping rules and the DESCRIPTION/`default.nix`
  parser in the audit.
- Install paths for non-Claude harnesses (verify each).
- Template comment wording; README prose.
