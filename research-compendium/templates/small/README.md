# {{title}}

<!-- This README is the front page of the compendium: a reader should learn
     what it is, how to get the data and how to rerun the analysis without
     opening any other file. Replace the comments with your own text. -->

## About

<!-- One paragraph: the question, the data, the main outputs, and the paper
     or report this compendium belongs to. -->

This repository is a research compendium
([Marwick, Boettiger & Mullen 2018](https://doi.org/10.1080/00031305.2017.1375986)):
the code, notebooks and software environment behind *{{title}}*, organised so
that others can inspect and rerun the analysis.

## Layout

```
{{layout_tree}}
```

## Environment

Every tool comes from a pinned [Nix](https://nixos.org/download/) environment
defined in `default.nix`: one fixed nixpkgs commit decides the versions of R,
the R packages and Quarto. With Nix installed, from the project root:

```sh
nix-shell                     # interactive shell with everything installed
nix-shell --run "<command>"   # or run a single command in it
```

With [direnv](https://direnv.net/), run `direnv allow` once and the
environment loads whenever you `cd` into the folder.

To add an R package, list it in `DESCRIPTION` (under `Imports` if code in
`R/` uses it, otherwise under `Suggests`) **and** in `rpkgs` in
`default.nix`, then re-enter the shell. Do not install packages from R.

## Data

<!-- Where the data comes from, who may access it and how to request access,
     and under which terms or licence it is available. -->

The data is not part of this repository. Place the raw files in `data-raw/`
as described in `data-raw/README.md`, then build the analysis-ready data in
`data/`:

```sh
nix-shell --run "Rscript data-raw/make_data.R"
```

To try the code without access to the real data, build a small, seeded
synthetic dataset instead:

```sh
nix-shell --run "Rscript data-raw/make_synthetic.R"
```

## Running

Run every command from the project root, inside the environment. After
building `data/` (above), render the notebooks in `analysis/`:

```sh
nix-shell --run "quarto render analysis/explore.qmd"
```

When the project has tests (`tests/`) or a pipeline (`_targets.R`), run them
before rendering:

```sh
nix-shell --run "Rscript -e 'testthat::test_local()'"
nix-shell --run "Rscript -e 'targets::tar_make()'"
```

## Licence

The code is released under the MIT licence (see `LICENSE.md`). Data and text
are licensed separately: the data under the terms of its source or deposit,
and text and figures under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) unless stated
otherwise.

## Citation

<!-- Add the citation of the paper and of the archived release (with its
     DOI) once they exist. -->

If you use this code, please cite the paper it belongs to and the archived
release of this compendium.
