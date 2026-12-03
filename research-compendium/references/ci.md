# Continuous integration

The `ci` add-on adds one GitHub Actions workflow, `.github/workflows/check.yml`.
On every push and pull request it builds the pinned Nix environment from
scratch and runs the analysis end to end on the synthetic data. A green check
means a fresh clone runs.

```sh
python3 <skill-dir>/scripts/compendium.py add PATH ci     # or: new ... --addons ci
```

## What the workflow does

One job on `ubuntu-latest`, with read-only permissions:

| Step | Command | Runs at |
|---|---|---|
| Check out | `actions/checkout@v7` | every size |
| Install Nix | `cachix/install-nix-action@v32` | every size |
| Build the environment | `nix-shell --run "R --version"` | every size |
| Make the synthetic data | `nix-shell --run "Rscript data-raw/make_synthetic.R"` | every size |
| Run the tests | `testthat::test_local()` | when `tests/` exists (medium, large) |
| Run the pipeline | `targets::tar_make()` | when `_targets.R` exists (large) |
| Render the notebooks | `quarto render` for each `analysis/*.qmd`, from `analysis/` when `analysis/_targets.yaml` exists | every size |

One file serves every size and keeps working after growing: the test and
pipeline steps check whether `tests/` or `_targets.R` exist.

Details that matter:

- **No real data reaches CI.** It is not in git, and only
  `data-raw/make_synthetic.R` runs. Never add a step that downloads the real
  data, and never put data or credentials for it in repository secrets.
- `NIX_BUILD_SHELL: bash`. `default.nix` fetches its own pinned nixpkgs, so the
  runner has no `<nixpkgs>` on `NIX_PATH`. Without this setting `nix-shell`
  prints an error trace while looking for an interactive bash there, before
  falling back to the runner's bash.
- The action versions were checked on 2026-11-27 (install-nix-action v32.1.0,
  Nix 2.36; checkout v7). The install action enables flakes, which plain
  `nix-shell` ignores.
- In a large compendium, notebooks are rendered from `analysis/`, so that
  targets finds `analysis/_targets.yaml` and the store, as in the README.

## Cost and speed

The first build of each run downloads R, the R packages and Quarto (a few GB)
from the NixOS binary cache and builds what is not cached. With the current pin
that includes the patched Quarto (see [Nix environment](nix-environment.md)),
a short repackaging step. The workflow sets up no Nix store cache between
runs, so every run downloads the environment again. A cache (for example a
Cachix cache or the GitHub Actions cache through a Nix caching action) can
shorten runs; none is configured or tested here.

## Verification status

The workflow's steps were run locally, in order, with `bash --noprofile
--norc -eo pipefail` (as Actions runs them), an empty `NIX_PATH` and
`NIX_BUILD_SHELL=bash`: every step passed on a large scaffold with all add-ons
and on a small one. The skill repository's end-to-end script runs the same
commands (shell, synthetic data, tests, pipeline, notebooks) on every size,
the demos and a compendium grown from small to large; it passed on x86_64
Linux on 2026-12-02. Neither this workflow nor the skill repository's own CI
(which adds macOS) had run on GitHub's runners when this was written.

## Reproducing a CI failure locally

Run the same commands from the project root:

```sh
nix-shell --run "R --version"
nix-shell --run "Rscript data-raw/make_synthetic.R"
nix-shell --run "Rscript -e 'testthat::test_local()'"     # medium, large
nix-shell --run "Rscript -e 'targets::tar_make()'"        # large
nix-shell --run "cd analysis && quarto render results.qmd"
```

Common causes:

| Symptom | Cause |
|---|---|
| A package is missing in CI but present locally | It was installed outside Nix on the local machine (or loaded through `~/.Renviron`). Add it to DESCRIPTION and `rpkgs`. |
| `make_synthetic.R` works, a notebook fails on the real-data shape | The synthetic data no longer matches the real data's columns or types. Update the generator. |
| `tar_read()` fails in a notebook | The notebook needs a target that the pipeline does not build, or it is rendered from the wrong folder. |
| The build fails at the Quarto patch with `--replace-fail` | The pin moved and the patched text changed: drop or update the overlay. |

## Extending it

Possible additions, each a deliberate choice:

- **`R CMD check`** for medium and large compendia:
  `nix-shell --run "R CMD build . && R CMD check --no-manual *.tar.gz"`. The
  scaffolds pass with no NOTEs when DESCRIPTION has a maintainer e-mail.
- **A macOS job** (`macos-latest`, Apple Silicon) to check the environment on
  both supported platforms. install-nix-action v32 supports aarch64-darwin
  (not x86_64-darwin). Drop `NIX_BUILD_SHELL: bash` there: macOS's bash is 3.2,
  which nixpkgs refuses. Add a step after the Nix install that uses the pinned
  bash instead:
  `echo "NIX_BUILD_SHELL=$(nix-build default.nix -A pkgs.bashInteractive --no-out-link)/bin/bash" >> "$GITHUB_ENV"`.
- **The image** (`nix-build container.nix`) on Linux, to catch image-only
  failures. It is large; consider building it only on tags.

Keep the workflow free of anything that touches real data, the cluster, or
`hpc/site.env`.
