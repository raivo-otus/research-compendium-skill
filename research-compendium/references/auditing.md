# Auditing

`audit` checks a project against the compendium model and reports concrete,
fixable gaps. It is how existing projects are brought under the model, and how
to check a compendium after growing it or before sharing it.

```sh
python3 <skill-dir>/scripts/compendium.py audit PATH          # text
python3 <skill-dir>/scripts/compendium.py audit PATH --json   # {size, size_source, findings: [...]}
```

## How it behaves

- **Read-only, git included.** Files are only read. Git is asked only through
  `ls-files`, `log` and `check-ignore`, without refreshing the index or taking
  locks, and with the user's global excludes switched off.
- **Exit status**: 1 if any finding is an error; 0 when there are only
  warnings and info; 2 when PATH is not a directory.
- **Each finding** has a code, a severity (error, warning, info), a message,
  a fix and, usually, the path it is about (relative to the project; absolute
  paths in git's messages are redacted). In JSON:
  `{"code", "severity", "message", "fix", "path"}`.
- **Size**: the declared `Config/compendium/size`, or, when there is none, an
  inferred one (`_targets.R` means large, any `R/*.R` medium, otherwise small),
  reported as `SIZE_UNDECLARED`. Every check uses that size.
- **At most 20 findings per code** for per-file codes, then one summary finding
  ("... and N more").
- **A fresh scaffold audits clean**: info findings only, at every size, with
  `--demo`, with every add-on, and after growing small to medium to large.
- **It detects foreign layouts by file presence and shape** (renv, a flake, a
  rix-style `default.nix`) and reports them with a migration hint. It does not
  parse `renv.lock` or flakes.

## Bringing an existing project under the model

1. Run `audit` and go through the findings with the user. Explain each in one
   line; the messages say why the rule exists.
2. **Size.** If it is undeclared, compare the inferred size with the signals in
   [sizes and layout](sizes-and-layout.md) and agree on the size with the user.
   Then record it:
   `python3 <skill-dir>/scripts/compendium.py adopt PATH --size medium`.
   `adopt` writes only the `Config/compendium/size` line and changes nothing
   else. It needs a DESCRIPTION (create one first if the project has none) and
   refuses a DESCRIPTION that is not UTF-8, including one that declares a
   latin1 encoding; convert it first:
   `iconv -f latin1 -t utf-8 DESCRIPTION > DESCRIPTION.utf8`, move that over
   DESCRIPTION, set `Encoding: UTF-8`.
3. **Data findings first** (`DATA_TRACKED`, `DATA_IN_HISTORY`,
   `GITIGNORE_DATA`, `SITE_ENV_TRACKED`): they concern privacy and licences,
   and get worse with every commit and push.
4. **Then the environment** (`ENV_*`), then packages (`PKG_*`), then the
   container and the store.
5. **Warnings**: decide each with the user; some are deliberate.
6. Audit again until only info findings remain, or every remaining one is a
   documented decision.

Never "fix" a finding by deleting the user's files, rewriting git history or
force-pushing without the user's explicit go-ahead.

A handy source of correct files: scaffold a throwaway compendium of the same
size into a temporary folder with `new` (same package name), and copy
`default.nix`, `shell.nix`, `_targets.yaml` files or `container.nix` from it.
They come rendered, with the pin filled in.

## Migrating foreign environment layouts

| Found | Do |
|---|---|
| renv (`ENV_RENV`) | List the packages the code loads (`library()`, `pkg::`), put them in DESCRIPTION (Imports or Suggests) and `rpkgs`. `renv.lock` lists every dependency recursively; take only direct ones. Versions now come from the pin: if a specific version matters, choose a pin that has it, or use an override. Then delete `renv.lock`, `renv/` and the renv line in `.Rprofile`. |
| A flake (`ENV_FLAKE_ONLY`, or `ENV_NO_DEFAULT_NIX` with a flake.nix) | Move the nixpkgs pin and the package lists into a `default.nix` of the compendium shape. `flake.nix` may stay and import `default.nix` for people who like `nix develop`. |
| A rix-generated `default.nix` (`ENV_SINGLE_SHELL`) | Keep its pin; move its R packages into `rpkgs` and its other tools into `system_packages`; return the attribute set; make `shell.nix` select `.shell`. Stop regenerating the file with rix afterwards (rix can still help pick a pin). |
| No `shell.nix` (`ENV_NO_SHELL_NIX`) | Add the one-line `shell.nix`. |

The shape every compendium's `default.nix` has (see
[Nix environment](nix-environment.md)):
`{ system ? builtins.currentSystem }: ... { inherit pkgs rpkgs devOnly system_packages shell; }`.

## One finding per root cause: the default.nix decision tree

The audit reports exactly one finding about `default.nix`, for the first
matching case:

| Case | Code |
|---|---|
| `default.nix` exists but cannot be read | `ENV_DEFAULT_SHAPE` ("could not be read") |
| `default.nix` is missing (with or without a `flake.nix`) | `ENV_NO_DEFAULT_NIX` (its message mentions `flake.nix` when there is one) |
| `flake.nix` exists and `default.nix` only wraps it | `ENV_FLAKE_ONLY` |
| `default.nix` returns a single shell | `ENV_SINGLE_SHELL` |
| Anything else that breaks the shape | `ENV_DEFAULT_SHAPE`, listing every problem |

`shell.nix` is checked separately (`ENV_NO_SHELL_NIX`,
`ENV_SHELL_NIX_SELECT`). A flake or rix project usually gets one of those as
well: a separate file with a separate fix.

## Finding codes

### `NOT_GIT` (info)

**Trigger:** PATH is not a git repository, or git is not installed. Tracked
files and history are then not checked, and `GITIGNORE_DATA` reads the
`.gitignore` files itself.
**Fix:** `git init`, then commit the code; `.gitignore` keeps the data out.
A git *failure* inside a repository is not `NOT_GIT`: it is reported as an
error under `DATA_TRACKED` or `DATA_IN_HISTORY`.

### `SIZE_UNDECLARED` (info)

**Trigger:** there is no DESCRIPTION, it declares no `Config/compendium/size`,
or it declares an unknown size. The message gives the inferred size.
**Fix:** agree on the size with the project's owner, then
`compendium.py adopt PATH --size <size>`.

### `SIZE_MISSING_FILES` (error)

**Trigger:** a file that every compendium of this size has is missing:

| Size | Required |
|---|---|
| small | `DESCRIPTION`; a README (`README`, `README.md`, `.Rmd`, `.qmd`, `.txt`, any case); a licence file (`LICENSE` or `LICENSE.md`); `.gitignore`; an R script in `data-raw/` that builds `data/`; a synthetic-data script in `data-raw/` (its name contains synth, simul, fake, dummy, toy or mock); `analysis/` |
| medium | adds `NAMESPACE`, `R/`, `man/`, `tests/testthat.R`, `tests/testthat/` |
| large | adds `_targets.R` |

(`default.nix`, `shell.nix`, `container.nix` and the `_targets.yaml` files
have codes of their own.) A DESCRIPTION that cannot be read is also reported
here: one that is not UTF-8 and declares no latin1 `Encoding`, or one without
read permission. Its size and package lists are then not checked. A
DESCRIPTION that declares `Encoding: latin1` is read normally.
**Fix:** add the file (the templates show what it holds), or record the size
the project really is with `adopt`. For the synthetic-data script, see
[data](data.md). For an unreadable DESCRIPTION, save it as UTF-8 and set
`Encoding: UTF-8`.

### `SIZE_EXTRA` (warning)

**Trigger:** a file of a larger size is present, for example `R/` in a small
compendium or `_targets.R` in a medium one.
**Fix:** if the project has outgrown its size, `compendium.py grow PATH --to
<size>` (or `adopt` the larger size when all its files already exist).
Otherwise move the file out of the project.

### `DATA_TRACKED` (error)

**Trigger:** git tracks a data file: anything under `data/`, or anything under
`data-raw/` other than R scripts (`.R`, `.r`), `README.md` and `MANIFEST*`.
Files that only keep a folder (`.gitkeep`, `.keep`, `.gitignore`) are not
data. A tracked `data` or `data-raw` that is itself a symbolic link is
reported too: the path it holds belongs to one machine and can name private
storage. This code also reports that git could not list the tracked files, or
refused to read the repository (for example "dubious ownership"); the git
checks then did not run.
**Fix:** `git rm --cached -- <path>` (the file stays on disk), make sure
`.gitignore` covers it, commit. For a link: `git rm --cached -- data`, and
`/data` (no trailing slash) in `.gitignore`. Then see `DATA_IN_HISTORY`. For a
git failure: fix what git reports (an ownership problem needs
`git config --global --add safe.directory <path>`, which is the user's call)
and audit again.

### `DATA_IN_HISTORY` (error)

**Trigger:** a data path (as above) is in a commit on some branch but is not
tracked now. Anyone with a clone has the file. Also reports a failure of
`git log`.
**Fix:** tell the user first. If the repository has never been pushed or
shared, remove the file from the whole history before sharing:
`git filter-repo --invert-paths --path <path>` (git-filter-repo is a separate
tool, for example `nix-shell -p git-filter-repo`). If it was pushed, treat the
data as disclosed: rewriting history does not remove existing copies, and the
data's owner may need to know. List the paths with
`git log --all --name-only --format= -- data data-raw`.

### `DATA_RAW_SCRIPT_UNTRACKED` (warning)

**Trigger:** an R script in `data-raw/` is not tracked by git. The scripts
that build `data/` are the only record of how it was made. Checked only once
the repository tracks DESCRIPTION, so a scaffold before its first commit is
not flagged.
**Fix:** `git add -- data-raw/<script>.R` and commit. If `.gitignore` ignores
it, keep `/data-raw/*` and add `!/data-raw/*.R` after it. A script ending in
`.r` is not re-included by the template's rules: rename it to `.R`, or add
`!/data-raw/*.r` after `/data-raw/*`.

### `GITIGNORE_DATA` (error)

**Trigger:** the project's own `.gitignore` files would not ignore a data file
in `data/` (probe `data/x.rds`) or in `data-raw/` (probe `data-raw/x.csv`).
Rules that exist only in `.git/info/exclude` or a global excludes file do not
count, because a clone does not get them. When `data` is a symbolic link, the
probe is the link: a rule ending in `/` (such as `/data/`) matches folders
only, never a link, so `git add` would track the link.
**Fix:** add the template's rules: `/data` (no trailing slash: it covers a
folder and a link), `/data-raw/*`, `!/data-raw/*.R`, `!/data-raw/README.md`,
`!/data-raw/MANIFEST*`. See [data](data.md).

### `SITE_ENV_TRACKED` (error)

**Trigger:** git tracks `hpc/site.env`, which holds one user's account and
login host.
**Fix:** `git rm --cached hpc/site.env`, make sure `.gitignore` has
`/hpc/site.env`, commit. `hpc/site.env.example` is the shared copy. Earlier
commits still hold the values; tell the user.

### `ENV_NO_DEFAULT_NIX` (error)

**Trigger:** there is no `default.nix`. It pins nixpkgs and lists the packages
every user, CI run and image gets. With a `flake.nix` present, the message
says the flake does not replace it: `shell.nix`, `container.nix` and the
compendium tools read `default.nix`.
**Fix:** write `default.nix` in the compendium shape (copy it from a throwaway
scaffold, see above). From a flake: move the pin and the package list into it;
`flake.nix` may then import it.

### `ENV_DEFAULT_SHAPE` (error)

**Trigger:** `default.nix` is not a flake wrapper or a single shell, but
breaks the contract: it is not a function, it is a function without a
`system` argument, or its result lacks any of `pkgs`, `rpkgs`, `devOnly`,
`system_packages`, `shell`. All problems are listed in one finding. A
`default.nix` that cannot be read is reported here too.
**Fix:** make it `{ system ? builtins.currentSystem }:` returning
`{ inherit pkgs rpkgs devOnly system_packages shell; }`, as the template does.
`shell.nix` selects `.shell`; `container.nix` passes `system` and uses `pkgs`,
`rpkgs` and `system_packages`; `grow` and `add` rely on the same names.

### `ENV_NO_SHELL_NIX` (error)

**Trigger:** there is no `shell.nix`, so `nix-shell` and direnv's `use nix` do
not enter the project's environment.
**Fix:** create `shell.nix` containing `(import ./default.nix { }).shell`.

### `ENV_SHELL_NIX_SELECT` (error)

**Trigger:** `shell.nix` does not import `./default.nix` (or `./.`) and select
its `shell` attribute.
**Fix:** make `shell.nix` exactly `(import ./default.nix { }).shell`.

### `ENV_SINGLE_SHELL` (warning)

**Trigger:** `default.nix` returns a single shell (`in pkgs.mkShell { ... }`),
as rix generates, so `container.nix` and the tools cannot reuse its package
list.
**Fix:** convert it to the compendium shape (see "Migrating foreign
environment layouts" above) and make `shell.nix` select `.shell`.

### `ENV_RENV` (warning)

**Trigger:** renv is set up: `renv.lock`, `renv/`, or an `.Rprofile` that
sources `renv/activate.R`. renv would install a second, unpinned package set.
**Fix:** move the packages into DESCRIPTION and `rpkgs`, then delete
`renv.lock`, `renv/` and the renv line in `.Rprofile` (see the migration table
above).

### `ENV_FLAKE_ONLY` (warning)

**Trigger:** `flake.nix` exists and `default.nix` only hands on what the flake
defines (flake-compat, `getFlake`, `defaultNix`, `shellNix`, or an import of
`./flake.nix`). A missing `default.nix` is `ENV_NO_DEFAULT_NIX` instead.
**Fix:** move the pin and the package list into a `default.nix` of the
compendium shape; `flake.nix` may import it.

### `PKG_MISSING_IN_NIX` (error)

**Trigger:** DESCRIPTION lists a package (in Depends, apart from R, Imports or
Suggests) whose nixpkgs name (`.` becomes `_`) is not in `rpkgs`. The
environment then has it only if another package happens to pull it in. Only
the 14 base packages (`base`, `compiler`, `datasets`, `graphics`, `grDevices`,
`grid`, `methods`, `parallel`, `splines`, `stats`, `stats4`, `tcltk`, `tools`,
`utils`) are exempt. Recommended packages (`Matrix`, `MASS`, `survival`, ...)
are not: nixpkgs builds R without them and the shell is `pkgs.R` plus `rpkgs`,
so an undeclared one can work in the image (whose R wrapper adds them) and fail
in the shell.
`rpkgs` is read between the `compendium:rpkgs` markers; without markers, from
the `rpkgs = ...;` binding (`inherit (... rPackages)`, a bare `inherit`, or
`with pkgs.rPackages; [ ... ]`); without that binding, from every
`inherit (... rPackages)` block.
**Fix:** add the name to `rpkgs` between the markers and re-enter the shell. A
package nixpkgs lacks, or a patched one, goes into the package set through
`rPackages.override` first ([Nix environment](nix-environment.md)).
**Exception:** a package that is broken on one platform and that `default.nix`
adds outside the markers for the other platform only, on purpose (the last
resort in [Nix environment](nix-environment.md), "A package broken on one
platform"), is still reported. Leave it, and keep the README note that says
which platform lacks it. Moving the name between the markers would break the
shell on that platform again.

### `PKG_MISSING_IN_DESCRIPTION` (warning)

**Trigger:** `rpkgs` lists a package that DESCRIPTION does not.
(`languageserver` and `roxygen2`, the template's developer tools, are
tolerated.)
**Fix:** if the code uses it, add the R package to Imports (used in `R/`) or
Suggests (notebooks, tests, pipeline). A developer tool goes in `devOnly`.
Otherwise remove it from `rpkgs`.

### `PKG_INSTALL_CALLS` (warning)

**Trigger:** R code installs packages. The patterns are `install.packages(`,
`renv::` (any renv call), `pak::`, `remotes::install_`,
`BiocManager::install` and `devtools::install`. Scanned: `_targets.R`, and
`.R`, `.r`, `.qmd`, `.Rmd`, `.rmd` files under `R/`, `analysis/`, `data-raw/`
and `manuscript/`; only the R code chunks of notebooks, without comments and
string contents. One finding per file, with the first line and a count.
**Fix:** remove the call; add the package to DESCRIPTION and `rpkgs`; re-enter
the shell.

### `CONTAINER_MISSING` (error)

**Trigger:** a large compendium has no `container.nix`.
**Fix:** add it from the large template (from a throwaway scaffold, or
`templates/large/container.nix` with `{{image_name}}` replaced by the package
name in lower case). It imports `./default.nix` and lists no packages.

### `CONTAINER_OWN_PKGS` (error)

**Trigger:** `container.nix` does not import `./default.nix`, or names R
packages itself (`rPackages`). The image's software could then drift from the
shell's.
**Fix:** `env = import ./default.nix { inherit system; };` and
`env.pkgs.rWrapper.override { packages = env.rpkgs; }`; list packages only in
`default.nix`.

### `CONTAINER_DATA` (error)

**Trigger:** `container.nix` puts data, or the whole project, into the image:
a path `./data`, `./data-raw` or `./.`, also inside a string such as
`"${./data}"`, which Nix evaluates. Comments do not count.
**Fix:** remove it. The project is mounted at `/work` when the container runs
(`docker -v "$PWD:/work"`, Apptainer `--bind`).

### `STORE_YAML_MISSING` (error)

**Trigger:** a large compendium lacks `_targets.yaml` or
`analysis/_targets.yaml`; the pipeline and the notebooks must agree on the
store.
**Fix:** add them from the large template: `main: store: _targets` in the
root, `main: store: ../_targets` in `analysis/`.

### `STORE_YAML_MISMATCH` (error)

**Trigger:** `analysis/_targets.yaml` or `manuscript/_targets.yaml` points at
another store than the root `_targets.yaml` (targets' default, `_targets`,
when it sets none). Checked at large size, or whenever a root `_targets.yaml`
exists.
**Fix:** set `main: store:` in that file to the path the fix gives (usually
`../_targets`).

### `NOTEBOOK_STORE_PATH` (warning)

**Trigger:** a notebook in `analysis/` (`*.qmd`, R chunks only) picks the
targets store itself: a `tar_*()` call with a `store =` argument, any
`tar_config_set()`, or a string that is a path into `_targets` (such as
`"../_targets"`). `store =` in other functions (`dplyr::mutate(store = ...)`)
and the string `"_targets.yaml"` do not count.
**Fix:** remove the path: `analysis/_targets.yaml` points targets at the store,
so notebooks call `targets::tar_read(name)` and nothing else. See
[pipeline and notebooks](pipeline-and-notebooks.md).

### `HPC_WITHOUT_LARGE` (error)

**Trigger:** `hpc/` exists, but the compendium is small or medium. The `hpc`
add-on runs the targets pipeline in the container image, which only a large
compendium has.
**Fix:** grow to large (`compendium.py grow PATH --to large`), or remove
`hpc/`.
