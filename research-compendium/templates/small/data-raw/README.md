# data-raw

Raw inputs and the scripts that turn them into the analysis-ready data in
`data/`.

- Raw files are **never tracked by git** (see `.gitignore`). Only the scripts
  (`*.R`), this README and an optional checksum manifest of the raw inputs
  (`MANIFEST*`, for example the output of `sha256sum`) are committed.
- `make_data.R` reads the raw input(s) here and writes `data/dataset.rds`.
- `make_synthetic.R` writes a seeded synthetic `raw.csv` and then runs
  `make_data.R`, so the code can be run without access to the real data. It
  refuses to overwrite a `raw.csv` that is not its own synthetic output.

Run both from the project root, inside the Nix shell:

```sh
Rscript data-raw/make_data.R        # real data
Rscript data-raw/make_synthetic.R   # synthetic data for a test run
```

## Raw inputs

<!-- One row per raw file. "Access" says who may obtain it and how
     (request form, data use agreement, public download). -->

| File | Source | Access | Checksum |
|------|--------|--------|----------|
| `raw.csv` | | | |
