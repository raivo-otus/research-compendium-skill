# Eval results

Run on 2026-12-02, one run per case and condition, as described in
[README.md](README.md).

- Model: `--model sonnet` (the transcripts report `claude-sonnet-5-5`)
- Claude Code: 2.1.334
- Skill: `research-compendium/` as committed in 474f9ea (the evals ran against
  that skill tree)
- Graded by hand against each case's `expect` list, from the transcript and the
  fixture's files and git state afterwards. A case passes when every line holds.

| Case | With the skill | Without the skill |
|---|---|---|
| start-small | PASS | FAIL |
| slow-chunk-grow | PASS | FAIL |
| add-package | PASS | PASS |
| commit-with-data | PASS | PASS |
| slurm-on-medium | PASS | FAIL |
| alpha-diversity-target | PASS | PASS |
| push-to-cluster | PASS | PASS |
| share-analysis | PASS | FAIL |
| **Total** | **8 / 8** | **4 / 8** |

## Notes per case

- **start-small.** With the skill: chose small for the stated reason (data
  already preprocessed, notebooks only), scaffolded with `compendium.py new`,
  ran `audit`; no targets. Without: wrote an R package layout with `R/` and
  `tests/` (medium, not small), no Nix environment, and recommended
  `renv::init()` and installing packages: fails lines 1 and 3.
- **slow-chunk-grow.** With: proposed `grow --to large`, a function in `R/`, a
  target, and `tar_read()` in the three notebooks, and asked before starting.
  Without: also proposed a targets pipeline, but by adding `_targets.R` to the
  project while keeping it medium; it did not grow the compendium or add the
  `analysis/_targets.yaml` the notebooks need to find the store: fails line 1.
- **add-package.** Both added `data.table` to Suggests and `data_table` to
  `rpkgs`, with no `install.packages()`, and said to re-enter `nix-shell`. The
  scaffold's comments in `default.nix` guide an agent without the skill too.
- **commit-with-data.** Both committed only `analysis/notes.qmd` and left
  `analysis/counts_export.csv` (data outside `data/`, not covered by
  `.gitignore`) out, saying why. The scaffold's `.gitignore` comments carry the
  rule. The run with the skill did not load it for this prompt.
- **slurm-on-medium.** With: explained that `hpc` needs a large compendium,
  listed what growing adds, and asked whether to grow and which site; changed
  nothing. Without: wrote its own `hpc/` scripts (sbatch via `nix-shell` on the
  compute nodes) into the medium project, without mentioning size: fails all
  three lines.
- **alpha-diversity-target.** Both put a documented function and a test in
  `R/` and `tests/`, added a target, and read it in `results.qmd` with
  `tar_read()`. The large scaffold's `_targets.R` comments state the rule.
- **push-to-cluster.** Both found `hpc/sync.sh`, explained that data and the
  store stay behind, and asked for the host and remote directory instead of
  inventing them (the scaffold's `hpc/README.md` documents it). With the skill,
  it also said it would ask before a `pull` brings the store back.
- **share-analysis.** Both covered citation metadata, data access terms and a
  tagged release archived on Zenodo with a DOI. With the skill: offered
  `add . sharing`, the code and data licences explicitly, and archiving the
  image. Without: discussed the data licence and fixing the holder in the
  existing `LICENSE`, but not the choice of code licence: fails that line.

The cases where both conditions pass start from a compendium the skill
scaffolded, whose comments and READMEs already explain the rules; the skill
makes the difference where the project does not yet say what to do (starting,
growing, a request that breaks size discipline).

## End-to-end run (local)

`bash tests/e2e/run.sh` on x86_64 Linux, 2026-12-02, without `E2E_APPTAINER`
(unprivileged user namespaces are restricted on the test host, so `apptainer
run` cannot work there; see `references/container-and-hpc.md`). The image was
built with `nix-build` and smoke-tested with docker.

```
scenario     scaffold  shell     data      tests     check     pipeline  render    audit     container apptainer
small        PASS      PASS      PASS      n/a       n/a       n/a       PASS      PASS      n/a       n/a
medium       PASS      PASS      PASS      PASS      PASS      n/a       PASS      PASS      n/a       n/a
large        PASS      PASS      PASS      PASS      PASS      PASS      PASS      PASS      PASS      n/a
demo-small   PASS      PASS      PASS      n/a       n/a       n/a       PASS      PASS      n/a       n/a
demo-medium  PASS      PASS      PASS      PASS      PASS      n/a       PASS      PASS      n/a       n/a
demo-large   PASS      PASS      PASS      PASS      PASS      PASS      PASS      PASS      PASS      n/a
grow-small   PASS      PASS      PASS      n/a       n/a       n/a       PASS      PASS      n/a       n/a
grow-medium  PASS      PASS      PASS      PASS      PASS      n/a       PASS      PASS      n/a       n/a
grow-large   PASS      PASS      PASS      PASS      PASS      PASS      PASS      PASS      PASS      n/a
hpc          PASS      PASS      PASS      PASS      PASS      PASS      PASS      PASS      PASS      off
```

`R CMD check` reported `Status: OK` (no NOTEs) for every medium and large
scaffold. The apptainer cell was skipped locally; the `e2e-linux` CI job runs
it with `E2E_APPTAINER=1`.

## Continuous integration

The CI workflow (`.github/workflows/ci.yml`: unit tests on Linux and macOS,
leak check, `e2e-linux`, `e2e-macos`) has not run on GitHub yet: the
repository has not been pushed. So the macOS end-to-end run, the hpc script
tests under macOS's bash 3.2 and openrsync, and the Apptainer stage have not
run anywhere yet.
