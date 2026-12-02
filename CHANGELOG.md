# Changelog

All notable changes to this repository. Versions follow
[Semantic Versioning](https://semver.org/); the version is also recorded in
`CITATION.cff`.

## 0.1.0 (unreleased)

First release.

### The skill (`research-compendium/`)

- `SKILL.md` with the model in brief (the paper's three principles, Nix and
  {targets}), size table and signals, the rules that always apply, where
  things go, the script and workflows; ten topic references.
- Templates for three sizes as overlays (small, medium, large), add-ons `ci`
  (GitHub Actions), `manuscript` (Quarto), `sharing` (CITATION.cff,
  .zenodo.json) and `hpc` (Apptainer + SLURM, large only, with `generic-slurm`
  and `csc` site profiles), and a `--demo` layer (vegan on synthetic community
  counts) for every size.
- `scripts/compendium.py` (Python 3.9+, standard library only): `new`,
  `grow`, `add`, `adopt` and `audit` (with `--json`).

### Repository

- `install.sh`: installs the skill into a skills folder with a fingerprint
  record and refuses to overwrite local edits unless `--force`.
- Unit tests (`tests/unit/`), an end-to-end script (`tests/e2e/run.sh`), agent
  evals (`tests/evals/`), a CI workflow for Linux and macOS, and a leak guard
  (`tools/leak_check.py`, with a pre-commit hook and a local denylist).
- README, citation metadata and a release checklist (`docs/RELEASE.md`).

### Tested versions

nixpkgs b79fb1868026 (nixpkgs-26.05-darwin, 2026-11-24), R 4.5.3, Quarto
1.9.37, targets 1.12.0, tarchetypes 0.14.0, crew 1.3.0, testthat 3.3.2,
pkgload 1.5.0, vegan 2.7-3, Apptainer 1.5.5; end to end on x86_64-linux on
2026-12-02. macOS (aarch64-darwin): environments evaluated, not built.
Apptainer: image conversion only; SLURM: dry runs only. CI has not yet run on
GitHub.
