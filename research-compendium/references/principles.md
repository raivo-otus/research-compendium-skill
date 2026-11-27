# Principles: the paper, and what this skill changes

The foundation of this skill is:

> Marwick, B., Boettiger, C. & Mullen, L. (2018). Packaging Data Analytical
> Work Reproducibly Using R (and Friends). *The American Statistician* 72(1),
> 80–88. doi:[10.1080/00031305.2017.1375986](https://doi.org/10.1080/00031305.2017.1375986)

Read this file when a rule seems arbitrary, or when a project does not match
the templates and you need to decide what the rule is protecting.

## What a research compendium is

A research compendium is the collection of files behind one piece of research
(data preparation, analysis code, notebooks, the software environment and the
paper), organised so that another person can understand it and rerun it. The
paper's argument is that R users do not need to invent a structure for this:
the R package already is one, with conventions that tools and people know.

## The three principles

The paper gives three general principles. This skill applies them as follows.

| Principle (paraphrased) | How this skill applies it |
|---|---|
| 1. Organise files by the prevailing conventions of the community. For R, that is the R package layout. | Every compendium has a `DESCRIPTION`. Medium and large ones have `R/`, `man/`, `NAMESPACE` and `tests/`, so `R CMD check`, roxygen2, testthat and `pkgload::load_all()` work unchanged. |
| 2. Keep data, method and output clearly separate, while expressing how they relate. | Raw data in `data-raw/`, analysis-ready data in `data/`, code in `R/` and `_targets.R`, notebooks in `analysis/`. Data is read-only; output (rendered notebooks, the targets store) is disposable and can be regenerated. The scripts in `data-raw/` and the pipeline record how each piece follows from the previous one. |
| 3. Specify the computational environment that was used. | A pinned `default.nix` fixes the version of every package; the shell, CI and the container image are all built from it. |

## Small, medium and large

The paper describes compendia of three sizes and lets a project grow from one
to the next. This skill keeps the idea and adapts the contents:

- **Small**: metadata, a README, a licence, data and notebooks. The skill adds
  a pinned Nix environment at every size, because the environment is part of
  principle 3 however small the project.
- **Medium**: adds functions in `R/` with documentation. The skill also adds
  tests here (the paper puts tests at the large size), because a function
  shared by several notebooks changes all of them silently when it changes.
- **Large**: the paper adds tests, a container and a build tool (Make) here.
  The skill's large size adds a {targets} pipeline and a container image built
  by Nix. Continuous integration is an add-on at any size.

The paper also suggests shipping a small sample of the data so that others can
run the code. The skill does this with a seeded script,
`data-raw/make_synthetic.R`, whose output is never committed.

## What this skill changes, and why

| The paper used | This skill uses | Why |
|---|---|---|
| Docker for the environment, with packrat or checkpoint for R packages | One pinned `default.nix` (plain Nix, no flakes) | The same package set gives the development shell and the image, so the two cannot drift. A nixpkgs commit fixes system libraries and tools as well as R packages. Plain `nix-shell` works on any Nix install, including machines next to a cluster. |
| Make (or remake, drake) for running the analysis | {targets}, at the large size only | targets is drake's successor. It skips steps whose inputs did not change and runs branches in parallel. Small and medium projects do not pay its overhead. |
| Data inside the compendium where it can be shared | Data never tracked by git and never put in an image | Data can be large, licensed or about individuals, and git history keeps every version forever. Data is shared through its own deposit, under its own access rules. |
| CI and containers at the large size | CI as an add-on at any size; the container with every large compendium; HPC scripts as a separate add-on | A laptop project with a pipeline does not need cluster files. |

## Not an R package for CRAN

A compendium uses the package layout, but it is not a package for CRAN or
Bioconductor, and this skill is not for developing one. A compendium's job is
to reproduce one analysis, not to be installed and reused by others: it does not
need to pass CRAN's policies, and it keeps files (notebooks, data scripts, the
Nix files) that `.Rbuildignore` hides from `R CMD build`. `R CMD check` is still
useful for medium and large compendia, because it checks that the functions,
their documentation and their tests agree.

## Using the principles on projects that do not fit

The templates cover the common case. When a project differs, keep what each
rule protects:

- A rule about data protects people and licences, so it has no exceptions: a
  symbolic link from `data/` to scratch storage is fine, a committed CSV is not.
- A rule about the environment protects the next user's ability to rerun the
  analysis: any package the code loads must come from `default.nix`.
- A rule about layout protects other people's ability to find things: follow
  the convention unless the project already has a clear one, and then record
  the difference in the README.
