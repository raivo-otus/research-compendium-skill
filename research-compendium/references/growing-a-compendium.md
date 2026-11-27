# Growing a compendium

Moving up a size is a migration: `grow` adds the new size's files and
packages, and the agent then moves code into them. Grow when a signal appears,
and only as far as the signals justify.

| From | To | Signals |
|---|---|---|
| small | medium | The same code appears in two or more notebooks; a function needs a test. |
| medium | large | A step is slow enough that rerunning it hurts; many model fits or branches; several notebooks need the same expensive result; the analysis must run on a cluster. |

Explain the signal to the user and let them decide. Never grow just to have
the bigger layout.

## What `grow` does

```sh
python3 <skill-dir>/scripts/compendium.py grow PATH --to medium   # or --to large
```

1. Checks that DESCRIPTION exists and declares a known size smaller than the
   target. A project without `Config/compendium/size` must be adopted first
   (`compendium.py adopt`, after the user confirms the size).
2. Adds the files of each layer between the current and the target size. An
   existing file is never overwritten: it is reported as "skipped (already
   exists, kept as is)".
3. Adds the layer's packages to DESCRIPTION's Suggests (`pkgload`, `testthat`
   at medium; `crew`, `tarchetypes`, `targets` at large) and to `rpkgs` in
   `default.nix`, between the `compendium:rpkgs` markers. Without the markers
   it changes nothing in `default.nix` and makes "add these names to rpkgs"
   the first manual step.
4. At medium and above, sets `Roxygen: list(markdown = TRUE)` if DESCRIPTION
   has no Roxygen field.
5. Records the new size last.
6. Prints the manual steps.

`grow small --to large` applies both layers in one call and lists both sets of
manual steps. Some repeat (re-entering the shell, updating the README): do each
once.

`grow` never edits README.md, `.gitignore` or `.Rbuildignore`; the last two are
complete for every size already.

## Small to medium

Files added: `R/object_summary.R`, `man/object_summary.Rd`, `NAMESPACE`,
`tests/testthat.R`, `tests/testthat/test-object_summary.R`,
`analysis/summary.qmd`. `object_summary()` is a placeholder that shows the
pattern; replace it with the project's own functions, and delete it (with its
Rd file, test and notebook) once it is not needed.

Manual steps, as `grow` prints them, with notes:

1. **Move code that several notebooks repeat into documented functions in
   `R/`, then run `roxygen2::roxygenise()` in the shell** to update `man/` and
   `NAMESPACE`. Each function gets a roxygen block with `@param`, `@return` and
   `@export`. Call other packages as `pkg::fun()`. The first `roxygenise()`
   adds a `RoxygenNote` field to DESCRIPTION; that is expected.
2. **Add tests for those functions in `tests/testthat/`.** Test on small fixed
   inputs with values worked out by hand, not on the real data.
3. **In notebooks, load the functions with `pkgload::load_all(here::here())`**
   and replace the repeated code with calls.
4. **Update the Layout section of README.md** (`R/`, `man/`, `NAMESPACE`,
   `tests/`).
5. **Leave the shell and re-enter it** (`nix-shell`), so the new packages are
   there.

Also:
- A package that code in `R/` now uses moves from Suggests to **Imports** in
  DESCRIPTION. `rpkgs` stays as it is. `grow` does not move packages between
  fields.
- `R CMD check` needs a maintainer e-mail in `Authors@R`. If the compendium was
  created without `--author-email`, add `email = "..."` to the `cre` person
  (ask the user for it).
- Check: `nix-shell --run "Rscript -e 'testthat::test_local()'"`, render the
  notebooks, and optionally
  `nix-shell --run "R CMD build . && R CMD check --no-manual *.tar.gz"`.

## Medium to large

Files added: `_targets.R`, `_targets.yaml`, `analysis/_targets.yaml`,
`analysis/results.qmd`, `container.nix`. The skeleton pipeline has three
targets (`data_file`, `dataset`, `dataset_summary`); the last calls the
placeholder `object_summary()`.

Manual steps, as `grow` prints them, with notes:

1. **Move the steps that are expensive or shared by several notebooks into
   functions in `R/` and targets in `_targets.R`.** The pipeline starts from
   `data_file` (`data/dataset.rds`) and never reads `data-raw/`. A target is
   one line calling a function; the work stays in tested functions. See
   [pipeline and notebooks](pipeline-and-notebooks.md) for what belongs where
   and how to name targets.
2. **In the notebooks, replace those computations with
   `targets::tar_read(<target>)`.** No store paths: `analysis/_targets.yaml`
   handles that.
3. **Leave the shell and re-enter it** so targets and crew are there, then run
   `targets::tar_make()` and check the steps with `targets::tar_manifest()`.
   `targets::tar_visnetwork()` draws the graph but needs visNetwork: add it to
   `devOnly` in `default.nix`, not to DESCRIPTION.
4. **Build the container image** with `nix-build container.nix -o
   result-image` (on macOS this needs a Linux builder; see
   [container and HPC](container-and-hpc.md)).
5. **Update the Layout and Running sections of README.md** (`_targets.R`,
   `container.nix`; run `targets::tar_make()` before rendering the notebooks).

Then render the notebooks from `analysis/` after `tar_make()`:
`nix-shell --run "cd analysis && quarto render results.qmd"`.

Only after this, and only if the analysis must run on a cluster, add the `hpc`
add-on (`compendium.py add PATH hpc --profile ...`).

## After growing

Run the audit. A correctly grown compendium gives only info findings (such as
`NOT_GIT` outside git):

```sh
python3 <skill-dir>/scripts/compendium.py audit PATH
```

A scaffold made with `new --size large` and one grown from small have the
same files and packages; only the README differs, because `grow` leaves the
README to the user.

## The demo as the worked upgrade path

`new --demo` (only `new` accepts it) fills the skeleton with one analysis
written for each size: synthetic community counts, Shannon diversity,
Bray-Curtis dissimilarities and a PERMANOVA with vegan. Comparing the three
shows exactly what growing means for real code. Scaffold them in a temporary
folder and diff:

```sh
for s in small medium large; do
  python3 <skill-dir>/scripts/compendium.py new "demo-$s" --size "$s" --demo \
    --name demopkg --title "Demo" --author-given Ada --author-family Example \
    --author-email ada@example.org
done
diff -ru demo-small demo-medium
diff -ru demo-medium demo-large
```

What changes:

| | small | medium | large |
|---|---|---|---|
| `data-raw/` | `make_synthetic.R` (24 sites, 30 species, a treatment that raises five species) and `make_data.R` (counts matrix plus sample table in `data/dataset.rds`) | same | same |
| Analysis code | inline in `analysis/explore.qmd`: `vegan::diversity()`, `vegan::vegdist()`, `vegan::adonis2()` | moved to `R/diversity.R` as `alpha_shannon()`, `beta_bray()`, `test_treatment()`, documented in `man/` and exported in `NAMESPACE` | same functions |
| Tests | none | `tests/testthat/test-diversity.R`: fixed matrix, hand-computed values, structure of the PERMANOVA table, a wrong site order refused | same |
| Notebooks | `explore.qmd` computes | `explore.qmd` calls the functions after `load_all()` | `explore.qmd` as medium; `results.qmd` reads `alpha`, `dataset`, `permanova` with `tar_read()` |
| Pipeline | none | none | `data_file -> dataset -> alpha, beta -> permanova` |
| vegan in DESCRIPTION | Suggests (notebook only) | Imports (used in `R/`) | Imports |

The demo's medium and large layers replace the skeleton's placeholders
(`object_summary()`, its Rd file, its test and `analysis/summary.qmd` are not
written at all), and demo files with the same path as a skeleton file replace
it.

Growing a demo compendium with `grow` adds the skeleton's placeholders, not the
next demo layer: the demo layers are a reference, not a starting point to grow.

## When growing goes wrong

| Symptom | Cause and fix |
|---|---|
| `grow` exits 2: "declares no Config/compendium/size" | Run `adopt` first, after confirming the size with the user. |
| `grow` exits 2: "already 'medium'" | `grow` only moves up. Going down is a manual change; record it with `adopt`. |
| "skipped ... (already exists, kept as is)" | Merge the template's content into the existing file by hand if it is needed (compare with `templates/<size>/`). |
| First manual step "Add these names to rpkgs" | `default.nix` has no `compendium:rpkgs` markers; add the names to `rpkgs` by hand. |
| `R CMD check` fails on the maintainer | Add an e-mail to the `cre` person in `Authors@R`. |
| A notebook fails with "could not find function" after the move | Add `pkgload::load_all(here::here(), quiet = TRUE)` at its top. |
| `tar_read()` fails in a notebook with no store | Run `targets::tar_make()` first, and render from `analysis/`. |
