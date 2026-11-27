# Sizes and layout

What each size contains, what every file is for, how to choose a size, and the
optional add-ons. The templates in `templates/` are the source of truth: when
this file and a template disagree, the template wins.

## Choosing a size

Start with the smallest size that fits, and grow when a signal appears.

| Signal | Means |
|---|---|
| The data arrives analysis-ready, or one script makes it so, and notebooks can compute directly from it | small |
| The same code appears in two or more notebooks | grow to medium |
| A function needs a test (it is shared, subtle, or a result depends on it) | grow to medium |
| A step takes long enough that rerunning it in notebooks hurts | grow to large |
| Many model fits, or the same step over many inputs (branches) | grow to large |
| Several notebooks depend on the same expensive result | grow to large |
| The analysis must run on a cluster (HPC) | grow to large, then add `hpc` |
| The data object arrives largely preprocessed and the computation fits a laptop | stay small or medium |

Size discipline is the point of having sizes. A pipeline, a container and
cluster scripts each cost maintenance; do not add them to a project that does
not need them, even if the user asks for "everything". Explain the trade-off
and let the user decide.

The size is recorded in DESCRIPTION:

```
Config/compendium/size: small
```

`grow` updates it. `adopt` writes it for an existing project, after the user
confirms the size. `audit` infers a size when none is declared (`_targets.R`
means large, any `R/*.R` medium, otherwise small) and says so.

## Small

```
.
├── DESCRIPTION      metadata; Imports = packages R/ code uses; Suggests =
│                    packages used only by tests, notebooks or the pipeline;
│                    Config/compendium/size
├── README.md        what this is, how to get the data, how to run it
├── LICENSE(.md)     code licence (data and text are licensed separately)
├── default.nix      pinned nixpkgs; R, R packages and Quarto
├── shell.nix        entry point for nix-shell (uses default.nix)
├── .envrc           optional: direnv loads the shell (`use nix`)
├── .gitignore       data is never tracked by git
├── .Rbuildignore    files R CMD build leaves out (complete for every size)
├── data-raw/        raw inputs (not tracked) + scripts that build data/
├── data/            analysis-ready data (not tracked, read-only)
└── analysis/        Quarto notebooks; compute directly from data/
```

| File | Notes |
|---|---|
| `DESCRIPTION` | `Package`, `Title`, `Authors@R`, `License: MIT + file LICENSE`, `Encoding: UTF-8`, `Imports`, `Suggests`, the size. A small skeleton suggests `here`, `knitr` and `rmarkdown` and imports nothing. |
| `README.md` | Sections: About, Layout, Environment, Data, Running, Licence, Citation. HTML comments mark what to fill in. Keep the Data section accurate: where the data comes from and how to get access. |
| `LICENSE`, `LICENSE.md` | R's two-line MIT stub (year, holder) and the full MIT text. See [sharing](sharing.md) for data and text licences. |
| `default.nix`, `shell.nix`, `.envrc` | The environment. See [Nix environment](nix-environment.md). |
| `.gitignore` | Complete for every size and add-on, so growing never edits it. See [data](data.md). |
| `.Rbuildignore` | Complete for every size. R reads each line, comments included, as a regular expression, so keep brackets and backslashes out of its comment lines. |
| `data-raw/make_data.R` | The one place where raw files are read and turned into `data/dataset.rds`. Run by hand, from the project root, inside the shell. |
| `data-raw/make_synthetic.R` | Writes a seeded synthetic raw file, then runs `make_data.R`. Refuses to overwrite a raw file that is not its own output. |
| `data-raw/README.md` | What the raw inputs are, where they come from, who may access them, and their checksums. |
| `analysis/explore.qmd` | A notebook that reads `data/` with `here::here("data", "dataset.rds")`. Quarto runs R in the notebook's folder, so paths go through `here::here()`. |

## Medium: adds shared, tested functions

```
├── R/  man/  NAMESPACE  functions shared by notebooks, roxygen-documented;
│                        notebooks call pkgload::load_all()
└── tests/testthat/      tests for the functions in R/ (and tests/testthat.R)
```

| File | Notes |
|---|---|
| `R/*.R` | Documented functions. The skeleton has one placeholder, `object_summary()`; replace it. After editing roxygen comments, run `roxygen2::roxygenise()` in the shell to update `man/` and `NAMESPACE`. |
| `tests/testthat/` | Tests for every function in `R/`. Run `testthat::test_local()` in the shell. |
| `analysis/summary.qmd` | Shows the pattern: `pkgload::load_all(here::here(), quiet = TRUE)`, then call the functions. |
| DESCRIPTION | Gains `Roxygen: list(markdown = TRUE)` and Suggests `pkgload`, `testthat`. A package that code in `R/` uses moves to Imports. |

`R CMD check --no-manual` passes on the medium and large scaffolds with no
NOTEs, given a maintainer e-mail in `Authors@R` (pass `--author-email` to
`new`). It is worth running before sharing, because it checks that code,
documentation and tests agree.

## Large: adds the pipeline and the image

```
├── _targets.R              pipeline for shared, heavy steps; uses functions in R/
├── _targets.yaml           targets store: _targets/ (not tracked)
├── analysis/_targets.yaml  store: ../_targets, so notebooks use tar_read()
└── container.nix           OCI image built from default.nix (software only)
```

| File | Notes |
|---|---|
| `_targets.R` | Starts from `data/dataset.rds` as a file target, sources `R/` with `tar_source()`, runs local crew workers (`COMPENDIUM_WORKERS`, else half the cores). See [pipeline and notebooks](pipeline-and-notebooks.md). |
| `_targets.yaml`, `analysis/_targets.yaml` | Both point at the same store, so a notebook calls `targets::tar_read(name)` with no path. Change both if the store moves. |
| `analysis/results.qmd` | Reads finished results with `tar_read()`. |
| `container.nix` | Builds the image from `default.nix`. See [container and HPC](container-and-hpc.md). |
| DESCRIPTION | Gains Suggests `crew`, `tarchetypes`, `targets`. |

## Add-ons

Add-ons are optional parts. `new --addons a,b` and `add PATH a` write the same
files, so adding one later gives the same result.

| Add-on | Sizes | Files | Purpose |
|---|---|---|---|
| `ci` | any | `.github/workflows/check.yml` | GitHub Actions: builds the environment and runs everything on the synthetic data. See [CI](ci.md). |
| `manuscript` | any | `manuscript/manuscript.qmd`, `references.bib`, `_targets.yaml` | The paper in Quarto (HTML and Word; PDF needs a TeX distribution in `system_packages`). Its `_targets.yaml` lets it `tar_read()` once the compendium is large. |
| `sharing` | any | `CITATION.cff`, `.zenodo.json` | Citation and archive metadata. The authors and ORCID iDs are `EDIT-ME` values that the user fills in. See [sharing](sharing.md). |
| `hpc` | large only | `hpc/` (scripts, README, `site.env.example`, `logs/`) | Apptainer and SLURM, driven by a site profile. See [container and HPC](container-and-hpc.md). |

Options:
- `--profile generic-slurm|csc` picks the site profile written to
  `hpc/site.env.example`. It is only valid together with `hpc` (default
  `generic-slurm`).
- `--demo` (only with `new`) replaces the skeleton's placeholders with a worked
  example: synthetic community counts, Shannon diversity, Bray-Curtis
  dissimilarities and a PERMANOVA with vegan. vegan is in Suggests at small
  (notebooks only) and in Imports at medium and large (functions in `R/` use
  it). It combines with `--addons`.

`hpc` on a small or medium compendium is refused (exit 2) with "run grow --to
large first" (from `add`) or "use --size large" (from `new`).

## Scaffolding values

`new` needs the package name, a one-line title and the author's given and
family names; the e-mail is optional but needed for `R CMD check`. The
package name follows R's rule: letters, digits and dots, at least two
characters, starting with a letter and not ending with a dot. The image name
is the package name in lower case.

The skill never bakes personal details into templates. Ask the user, or read
`git config user.name` and `git config user.email` and confirm them. `grow`
and `add` take the package name and title from DESCRIPTION, so they ask
nothing; the `sharing` add-on's author fields are therefore left as `EDIT-ME`.

## Files the skill never writes

`hpc/site.env` (the user's copy of the site profile, with account and login
host), `data/` contents, raw data, rendered output and the targets store. The
first is the user's; the rest are data or disposable output.
