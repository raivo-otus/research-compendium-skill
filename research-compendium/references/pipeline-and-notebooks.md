# Pipeline and notebooks: where computation lives

Each size puts computation in a different place. The rule behind all of them:
nothing expensive is computed twice, and every result can be traced back to
`data/` through committed code.

| Size | Notebooks (`analysis/*.qmd`) | `R/` | `_targets.R` |
|---|---|---|---|
| small | compute directly from `data/` | none | none |
| medium | call functions from `R/` | shared, documented, tested functions | none |
| large | read finished results with `tar_read()`; quick, targeted work | the functions the pipeline and notebooks call | every shared or expensive step |

## Small: notebooks compute from data/

```r
dataset <- readRDS(here::here("data", "dataset.rds"))
```

Quarto runs R with the notebook's folder as the working directory, so paths go
through `here::here()`, which finds the project root from DESCRIPTION. A
notebook never reads `data-raw/`. Render from the project root:

```sh
nix-shell --run "quarto render analysis/explore.qmd"
```

## Medium: notebooks call R/

```r
pkgload::load_all(here::here(), quiet = TRUE)
dataset <- readRDS(here::here("data", "dataset.rds"))
alpha <- alpha_shannon(dataset$counts)
```

`load_all()` reads `R/` from source, so an edited function shows up on the
next render without installing anything. Functions in `R/` are documented with
roxygen comments (run `roxygen2::roxygenise()` in the shell after editing them)
and tested in `tests/testthat/` (`testthat::test_local()`).

Packages: a package used by code in `R/` goes in DESCRIPTION's **Imports**;
one used only in notebooks, tests or the pipeline goes in **Suggests**. Call
functions as `pkg::fun()` in `R/`: it also works when the file is only sourced,
as `tar_source()` does at large size.

If a notebook recomputes something expensive that another notebook also
computes, that is the signal to grow to large, not to cache results by hand
(no `saveRDS()` of intermediate results into `data/` or `analysis/`).

## Large: a pipeline, and notebooks that consume it

### What goes into `_targets.R`

- The pipeline **starts from the object(s) in `data/`**, tracked as file
  targets, and never reads `data-raw/`:

  ```r
  tar_target(data_file, "data/dataset.rds", format = "file"),
  tar_target(dataset, readRDS(data_file)),
  ```

  As a file target, `data/dataset.rds` is hashed: rebuilding `data/` reruns
  exactly what depends on it. The `data-raw/` script stays the constructor (raw
  files to analysis-ready object), is run by hand and is never part of the
  pipeline, so raw files need not exist where the pipeline runs.
- Everything after construction: filtering, normalisation, aggregation,
  transformation.
- Every step that is slow or used by more than one notebook or by the
  manuscript: distances, diversity measures, ordinations, model fits,
  simulations, branches over inputs.
- The work itself lives in documented, tested functions in `R/`. A target is
  one line that calls a function. `tar_source()` loads `R/`.

### What stays in notebooks

Notebooks in `analysis/` are **consumers**: targeted downstream analyses,
figures and one-off checks that read results with `targets::tar_read()`. They
are rendered by hand, after `tar_make()`, outside the pipeline:

```sh
nix-shell --run "Rscript -e 'targets::tar_make()'"
nix-shell --run "cd analysis && quarto render results.qmd"
```

`analysis/_targets.yaml` (`main: store: ../_targets`) points targets at the
project's store, because Quarto runs R in `analysis/` and targets looks for
`_targets.yaml` in the working directory. So a notebook calls
`targets::tar_read(alpha)` with no path. `manuscript/_targets.yaml` does the
same for the manuscript add-on.

**Never hand-roll the store path in a notebook** (`tar_read(x, store = ...)`,
`tar_config_set()`, a string like `"../_targets"`, code that searches for the
store). It breaks when the notebook or store moves, and the audit reports it
as `NOTEBOOK_STORE_PATH`. If the store moves, change both `_targets.yaml`
files.

A notebook becomes a pipeline target (`tarchetypes::tar_quarto()`) only when it
is a deliverable that must rebuild whenever its inputs change, such as a report
sent to others. Exploration stays outside, so that a typo in a notebook never
invalidates the pipeline.

### Naming and shaping targets

- Name targets for what they hold, as nouns: `alpha`, `beta`, `permanova`,
  `model_fits`; not `run_model` or `step3`.
- Each target returns one object.
- Analysis targets return tidy data frames whose identity lives in the target
  name. For mapped targets, the keys are appended to the stem
  (`tarchetypes::tar_map()` does this), and the rows of a branch carry its
  key as a column, so combined results stay identifiable.
- Keep targets reasonably coarse: one per meaningful result, not one per line
  of code. Each target costs a stored object and a hash.

### Randomness

targets gives every target its own seed, derived from the target's name, so a
target that permutes or simulates gives the same result on every run and on
every machine with the same package builds. There is no need to call
`set.seed()` in pipeline functions. In notebooks, which targets does not seed, call
`set.seed()` before random steps (the demo does before its PERMANOVA).

### Parallel workers

The template runs targets with local crew workers:

```r
workers <- Sys.getenv("COMPENDIUM_WORKERS")   # set by the hpc jobs
# ... else half of this machine's cores
tar_option_set(controller = crew::crew_controller_local(workers = workers))
```

- `COMPENDIUM_WORKERS` sets the number; an invalid value stops with a clear
  message. The `hpc` job scripts set it from the cores the job was given.
- No target uses the worker count, so it is not part of any hash: changing it
  never reruns anything.
- The container sets `OMP_NUM_THREADS=1`: parallelism comes from the workers,
  and threaded BLAS or OpenMP inside every worker would oversubscribe the
  cores. Keep workers x threads per worker = cores.

### Running and inspecting

```sh
nix-shell --run "Rscript -e 'targets::tar_make()'"                  # build what is outdated
nix-shell --run "Rscript -e 'print(targets::tar_manifest())'"       # the targets and their commands
nix-shell --run "Rscript -e 'targets::tar_outdated()'"              # what would run
nix-shell --run "Rscript -e 'targets::tar_make(names = c(alpha))'"  # one target and what it needs
```

`tar_visnetwork()` needs visNetwork: add it to `devOnly` in `default.nix`, not
to DESCRIPTION. For debugging failed targets, branching, cues and storage
formats, use the targets manual (https://books.ropensci.org/targets/); this
skill only fixes how the pipeline sits in a compendium.

After moving the nixpkgs pin, rerun everything: targets does not track package
versions (see [Nix environment](nix-environment.md)).

### Packages for the pipeline

`targets`, `tarchetypes` and `crew` are in Suggests (the pipeline is not
package code). A package that only pipeline functions in `R/` use still goes
in Imports, because it is used from `R/`.

## The demo as a worked example

`new --demo` shows the same analysis at each size (synthetic community counts,
Shannon diversity, Bray-Curtis dissimilarities, a PERMANOVA):

- small: `analysis/explore.qmd` calls `vegan::diversity()`,
  `vegan::vegdist()` and `vegan::adonis2()` directly on `data/dataset.rds`.
- medium: the three steps become `alpha_shannon()`, `beta_bray()` and
  `test_treatment()` in `R/diversity.R`, with tests; the notebook calls them.
- large: `_targets.R` has `data_file -> dataset -> alpha, beta -> permanova`;
  `analysis/results.qmd` reads `alpha`, `dataset` and `permanova` with
  `tar_read()`.

See [growing a compendium](growing-a-compendium.md) for how to compare them.
