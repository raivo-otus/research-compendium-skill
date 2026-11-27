---
name: research-compendium
description: >-
  Set up, work in, grow, audit and share R research compendia (Marwick,
  Boettiger & Mullen 2018): an analysis project shaped like an R package, with
  a pinned Nix environment (default.nix), data kept out of git, Quarto
  notebooks and, at the large size, a {targets} pipeline and an OCI/Apptainer
  image. Use it when the user starts a reproducible R analysis project or
  mentions a research compendium; asks where code, data or notebooks belong;
  adds an R package to a Nix analysis environment; moves slow or shared steps
  into targets; builds the container image; runs the analysis on SLURM/HPC
  with Apptainer; or prepares an analysis to share, archive or cite (licences,
  CITATION.cff, a Zenodo DOI). Also use it whenever the working directory looks
  like a compendium: a DESCRIPTION with Config/compendium/size, or a
  DESCRIPTION next to analysis/ and default.nix. Not for developing R packages
  for CRAN or Bioconductor.
license: MIT
compatibility: >-
  The scripts need Python 3.9 or later (standard library only). Compendia need
  Nix (nix-shell; flakes not required). Building the image needs x86_64 Linux
  or a Linux builder; HPC use needs Apptainer and SLURM on the cluster.
---

# Research compendium

A research compendium holds the data preparation, analysis code, notebooks and
pinned software environment behind one piece of research, so that someone else
can inspect it and rerun it. This skill scaffolds compendia with a script, keeps
work inside them in the right place, grows them a size when needed, audits
existing projects against the model, and prepares them for a cluster or for
sharing.

## The model in brief

Three principles from Marwick, Boettiger & Mullen (2018):
1. Organise files by the community's conventions: for R, the R package layout.
2. Keep data, method and output separate. Data is read-only; output is disposable.
3. Specify the computational environment of the analysis.

Two layers this skill adds:
- **Nix** pins the environment: one `default.nix` gives the shell, CI and the image.
- **{targets}** runs heavy computation, but only in large compendia.

Why, and how the paper maps onto this skill: [principles](references/principles.md).

## Choose the size

Pick the smallest size that fits. When a signal for the next size appears,
`grow` adds its files; moving code into them is a step-by-step migration.

| Size | Choose it when | Adds |
|---|---|---|
| small | The data arrives analysis-ready (or one script makes it so) and notebooks can compute directly from it | `DESCRIPTION`, `README.md`, `LICENSE`, `default.nix`, `shell.nix`, `.gitignore`, `data-raw/`, `data/`, `analysis/*.qmd` |
| medium | The same code appears in two or more notebooks, or a function needs a test | `R/`, `man/`, `NAMESPACE`, `tests/testthat/` |
| large | Steps are slow enough that rerunning them hurts; many model fits or branches; several notebooks need the same expensive result; HPC is needed | `_targets.R`, two `_targets.yaml`, `container.nix` |

Stay small or medium when the data object arrives largely preprocessed and the
computation fits a laptop. The size is recorded in DESCRIPTION as
`Config/compendium/size`. Details per file: [sizes and layout](references/sizes-and-layout.md).

## Rules that always apply

1. **No data file is ever tracked by git**, raw or derived, and no data goes into
   a container image. In `data-raw/` only the R scripts, `README.md` and
   `MANIFEST*` checksum files are committed. See [data](references/data.md).
2. **The environment changes only through DESCRIPTION and `default.nix`.** A new R
   package goes into DESCRIPTION (Imports if `R/` uses it, else Suggests) and
   into `rpkgs` in `default.nix`; then re-enter the shell.
3. **Never** use `install.packages()`, renv, pak, remotes, BiocManager, `pip install`
   or conda in a compendium. A package nixpkgs lacks goes through
   `rPackages.override`: see [Nix environment](references/nix-environment.md).
4. **Run R, Rscript and Quarto inside the project shell**: `nix-shell --run "..."`
   from the project root, or an interactive `nix-shell` (or direnv `use nix`).
5. **Size discipline.** Do not add targets, a container or HPC scripts to a project
   that does not need them. Propose growing when the signals above appear, and
   let the user decide.
6. **`hpc` is for large compendia only.** For a cluster, grow to large first.
7. **Ask before any data moves between machines.** `hpc/sync.sh pull` brings the
   targets store back by default, and the store holds the data and everything
   derived from it: ask first, and offer `pull --code-only`. `--with-data` and
   `push --with-store` need the same question
   ([container and HPC](references/container-and-hpc.md)).
8. **Do not invent personal details.** Ask the user for the package name, title,
   author and e-mail, or read `git config user.name` and `user.email` and confirm.
   Confirm the size with the user before `adopt`.

## Where things go

| What | Where |
|---|---|
| Raw input files | `data-raw/` (ignored by git) |
| Script that builds the analysis-ready data | `data-raw/make_data.R` (committed, run by hand) |
| Seeded synthetic stand-in for the data | `data-raw/make_synthetic.R` (committed) |
| Analysis-ready data | `data/` (ignored, read-only by convention) |
| Exploration and one-off analyses | `analysis/*.qmd` (Quarto notebooks) |
| Code reused by notebooks (medium, large) | functions in `R/`, roxygen docs, tests in `tests/testthat/` |
| Slow or shared steps (large) | targets in `_targets.R`; notebooks read them with `targets::tar_read()` |
| The paper | `manuscript/` (`manuscript` add-on) |

More: [pipeline and notebooks](references/pipeline-and-notebooks.md).

## The script

All commands: `python3 <skill-dir>/scripts/compendium.py COMMAND ...`, where
`<skill-dir>` is the folder that holds this SKILL.md. Exit status 0 is success;
2 is a usage error or a refusal, and then nothing was written. `new`, `grow`
and `add` never replace an existing file; `grow` and `adopt` edit DESCRIPTION,
and `grow` also adds names to `rpkgs` in `default.nix`.

```sh
# Scaffold a new compendium (asks nothing; pass every value).
python3 <skill-dir>/scripts/compendium.py new PATH --size small|medium|large \
  --name PKG --title "One-line title" --author-given GIVEN --author-family FAMILY \
  [--author-email EMAIL] [--addons ci,manuscript,sharing,hpc] [--profile generic-slurm|csc] [--demo]

# Move up a size: adds files and packages, then prints manual steps.
python3 <skill-dir>/scripts/compendium.py grow PATH --to medium|large

# Add an add-on later (same files as new --addons).
python3 <skill-dir>/scripts/compendium.py add PATH ci|manuscript|sharing|hpc [--profile generic-slurm|csc]

# Check a project against the model (read-only, git included). Exit 1 on any error.
python3 <skill-dir>/scripts/compendium.py audit PATH [--json]

# Record the size of an existing project in DESCRIPTION, after the user confirms it.
python3 <skill-dir>/scripts/compendium.py adopt PATH --size small|medium|large
```

- `--name` is the R package name (letters, digits, dots). Pass `--author-email`
  for medium and large: `R CMD check` needs a maintainer e-mail.
- Add-ons: `ci` (GitHub Actions), `manuscript` (Quarto paper), `sharing`
  (CITATION.cff, .zenodo.json), `hpc` (Apptainer + SLURM; large only).
  `--profile` is allowed only together with `hpc`.
- `--demo` (only with `new`) fills the skeleton with a worked example: vegan on
  synthetic community data. Use it to show the user how a size works.
- `grow`, `add` and `new` print manual steps. Carry them out, or tell the user
  which ones are theirs (author details, site settings).

## Workflows

**Start a compendium.** Agree on the size from the signals above. Get the
names and e-mail (rule 8). Run `new`, with add-ons only if the user wants them.
Then follow the printed next steps: `git init` and a first commit, build the
synthetic data and render the notebook inside `nix-shell`. Finish with `audit`.

**Work in an existing compendium.** Read `Config/compendium/size` in DESCRIPTION
and put new code, data and computation where the table above says for that size.
When a signal for the next size appears, propose `grow` and explain why:
[growing a compendium](references/growing-a-compendium.md).

**Bring an existing project under the model.** Run `audit` and read the
findings with the user. Confirm the size, run `adopt`, then fix errors before
warnings, one root cause at a time: [auditing](references/auditing.md).

**Run on a cluster.** Large only. Build the image, add `hpc` with the site's
profile, and follow `hpc/README.md`: [container and HPC](references/container-and-hpc.md).

**Share or archive.** Licences, CITATION.cff, a tagged release archived with a
DOI: [sharing](references/sharing.md). Continuous integration: [CI](references/ci.md).

## References

| Read this | When |
|---|---|
| [principles.md](references/principles.md) | You need the reasons behind a rule, or the paper's mapping to this skill |
| [sizes-and-layout.md](references/sizes-and-layout.md) | Choosing a size; what each file is for; add-ons |
| [data.md](references/data.md) | Anything about data: `.gitignore`, raw vs analysis-ready, synthetic data, data committed by mistake |
| [nix-environment.md](references/nix-environment.md) | Adding packages; `default.nix` anatomy; GitHub or patched packages; moving the pin; macOS |
| [pipeline-and-notebooks.md](references/pipeline-and-notebooks.md) | What goes in notebooks, `R/` or `_targets.R`; the targets store; naming targets; workers |
| [container-and-hpc.md](references/container-and-hpc.md) | Building and running the image; Linux builder on macOS; Apptainer; SLURM; sync; site profiles |
| [growing-a-compendium.md](references/growing-a-compendium.md) | Moving small to medium to large, step by step |
| [auditing.md](references/auditing.md) | Every audit finding code and its fix; adopting an existing project |
| [sharing.md](references/sharing.md) | Licences, CITATION.cff, Zenodo, DOIs, archiving the image |
| [ci.md](references/ci.md) | The GitHub Actions workflow of the `ci` add-on |

## Tested versions

Verified against nixpkgs b79fb1868026 (branch nixpkgs-26.05-darwin, commit date 2026-11-24), R 4.5.3, Quarto 1.9.37 (with the template's quartoPandocFix overlay; pandoc 3.7.0.2), targets 1.12.0, tarchetypes 0.14.0, crew 1.3.0, testthat 3.3.2, pkgload 1.5.0, vegan 2.7-3 and Apptainer 1.5.5, on x86_64-linux, on 2026-11-27.

On macOS (aarch64-darwin) the environments were evaluated but not built.
Apptainer was verified only as far as converting the image (`hpc/build_sif.sh`);
running it was blocked on the test host. No real SLURM queue was used.
