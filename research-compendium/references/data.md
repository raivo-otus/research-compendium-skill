# Data

The rules for data hold at every size and have no exceptions. Data can be
large, licensed, or about individuals; git keeps every version of a committed
file forever, in every clone; a container image may be shared or archived.
So data stays out of both, and the code records how to rebuild it.

## The rules

1. **No data file is ever tracked by git**, raw or derived. Only the scripts
   in `data-raw/`, `data-raw/README.md` and an optional checksum manifest
   (`data-raw/MANIFEST*`) are committed.
2. **`data-raw/` holds the raw inputs and the scripts** that turn them into
   the analysis-ready object(s) in `data/`. The scripts are run by hand.
3. **`data/` holds the analysis-ready data**, and is read-only by convention:
   only the `data-raw/` scripts write it. Notebooks and the pipeline start
   from `data/` and never read `data-raw/`, so raw files only need to exist
   where `make_data.R` runs.
4. **Data never goes into a container image.** The project folder is mounted
   into the container at run time (at `/work`).
5. **The README's Data section says where the data comes from and how to get
   access.** `data-raw/README.md` lists each raw file with its source, access
   terms and checksum.
6. **A seeded synthetic dataset stands in for the real one**, made by the
   committed script `data-raw/make_synthetic.R` and never committed itself.
   CI and new users run everything on it.

## The .gitignore rules

The template's `.gitignore` is complete for every size and add-on. Its data
lines:

```gitignore
/data
/data-raw/*
!/data-raw/*.R
!/data-raw/README.md
!/data-raw/MANIFEST*
```

- `/data` has no trailing slash on purpose. It covers `data/` as a folder and
  as a symbolic link to scratch storage (a common layout on clusters and for
  large data). `/data/` matches folders only, so `git add -A` would track the
  link and the machine-specific path it holds.
- `/data-raw/*` ignores everything inside `data-raw/`; the `!` lines re-include
  the scripts, the README and manifests. Only `*.R` is re-included: name data
  scripts `*.R`, not `*.r` (or add `!/data-raw/*.r`).
- Rendered output is also ignored (`/analysis/*.html`, `*.pdf`, `*.docx`,
  `*_files/`, the same under `manuscript/`, `**/_freeze/`, `**/.quarto/`),
  because rendered notebooks can show individual-level data. So is the targets
  store (`/_targets/`), which holds every target's value, data included.

Only the project's own `.gitignore` files protect a clone. Rules in
`.git/info/exclude` or a global excludes file protect only one machine, and
the audit does not count them.

To check a path: `git check-ignore -v data/dataset.rds` prints the rule that
ignores it (nothing means it would be tracked).

## The data-raw scripts

`make_data.R` is the constructor: raw files in, `data/dataset.rds` out. It is
the one place where raw files are read, cleaned, typed, recoded and joined. It
stops with a clear message when it is not run from the project root, or when
a raw file is missing (and then points to `make_synthetic.R`).

`make_synthetic.R` writes a synthetic raw file with a fixed seed, then sources
`make_data.R`, so the synthetic data goes through the same construction as the
real data. Two safeguards matter and should be kept when adapting it:

- It refuses to overwrite a raw file that is not its own output (it compares
  checksums). Raw files are not in git, so an overwritten real file is gone.
- It stops when a write fails, rather than continuing with stale data.

The synthetic data should have the same shape as the real data (columns,
types, factor levels), not realistic values. The demo (`new --demo`) shows a
richer version: 24 sites by 30 species of negative binomial counts, with a
treatment that raises five species, so the analysis has a signal to find.

Run both from the project root, inside the shell:

```sh
nix-shell --run "Rscript data-raw/make_data.R"        # real data
nix-shell --run "Rscript data-raw/make_synthetic.R"   # synthetic stand-in
```

At the large size, the pipeline does not run `make_data.R`. It starts from
`data/dataset.rds` as a file target, so the raw files never need to exist where
the pipeline runs (a cluster, the container), and rebuilding `data/` reruns
exactly the targets that depend on it.

## Checksums of raw inputs

A manifest records which raw files the analysis was built from, without
committing them:

```sh
(cd data-raw && sha256sum *.csv > MANIFEST.sha256)   # on macOS: shasum -a 256
(cd data-raw && sha256sum -c MANIFEST.sha256)        # later: verify the files
```

Commit `MANIFEST.sha256`; it matches `!/data-raw/MANIFEST*`. Copy the
checksums into the table in `data-raw/README.md` too.

## Data in other places

| Situation | What to do |
|---|---|
| Data too large for the project disk | Keep it on scratch storage and make `data` a symbolic link to it. `/data` in `.gitignore` covers the link. |
| Data on a cluster | Place it there yourself, following its access rules. The `hpc` add-on mounts `SITE_DATA_DIR` at `/work/data`. `hpc/sync.sh` never copies data unless asked (`--with-data` plus `COMPENDIUM_SYNC_DATA=yes`). See [container and HPC](container-and-hpc.md). |
| Results of the pipeline | The targets store holds data-derived values. Treat it like data: it is not committed, and copying it off a cluster needs the same care as copying data. |
| Several analysis-ready objects | Write each to `data/` from `make_data.R` (or one script per object in `data-raw/`). At large, add one file target per object. |
| Data that may be shared | Deposit it in a data repository under its own licence (CC0 or CC-BY where possible) and cite that deposit in the README. Never in git. See [sharing](sharing.md). |
| Empty `data/` kept in git | Not needed: `new` creates `data/`, and `make_data.R` creates it if missing. A `.gitkeep` would be harmless (the audit does not count it as data), but `/data` ignores the folder, so it cannot be committed without forcing. |

## When data was committed by mistake

1. Untrack it, keeping the file on disk, and commit:
   `git rm --cached -- data/x.rds`, then make sure `.gitignore` covers it.
2. Earlier commits still hold it. If the repository was never pushed or shared,
   remove the file from the whole history before sharing
   (`git filter-repo --invert-paths --path data/x.rds`, then check
   `git log --all -- data/x.rds` is empty).
3. If it was pushed, treat the data as disclosed: tell the user, because the
   data's owner or an ethics or data protection contact may need to know.
   Rewriting history does not remove copies others already have.

The audit reports both cases (`DATA_TRACKED`, `DATA_IN_HISTORY`); see
[auditing](auditing.md).

## What the agent should do

- Before any `git add`, check that no data path would be staged
  (`git status --short`, `git check-ignore -v <path>`). Never use
  `git add -f` on anything under `data/` or `data-raw/` except scripts.
- When the user asks to "commit everything" with data in the tree, commit the
  code and explain why the data stays out.
- Never copy data into the container image, the CI workflow or an archive.
- Ask before moving data between machines, and check the data's access rules
  first.
