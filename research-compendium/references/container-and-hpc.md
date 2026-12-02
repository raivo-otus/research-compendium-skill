# Container image and HPC

Every large compendium has `container.nix`, which builds an OCI image with
the compendium's software. The `hpc` add-on (large only) adds the scripts that
run that image on a SLURM cluster with Apptainer. A laptop project with a
pipeline carries no cluster files.

The principle throughout: **the image holds software only.** The project
folder (code, `data/`, the targets store) is mounted at `/work` when the image
runs, so data never ends up in an image, and one image serves every version of
the code.

## The image

`container.nix` imports `default.nix` and never lists packages of its own, so
the image and the shell cannot drift:

```nix
{ system ? "x86_64-linux", tag ? "latest" }:
let
  env = import ./default.nix { inherit system; };
  rEnv = env.pkgs.rWrapper.override { packages = env.rpkgs; };
  ...
in env.pkgs.dockerTools.buildLayeredImage { ... }
```

What it contains, and why:

| Part | Why |
|---|---|
| R wrapper with exactly `rpkgs` | The same package builds as the shell. `devOnly` is left out. |
| `system_packages` without `pkgs.R` | Quarto and other tools from `default.nix`. R is left out because the wrapper provides it (both would claim `bin/R`). |
| bash, coreutils, cacert, fontconfig | What a bare image lacks: a shell (also R's `system()`), CA certificates for HTTPS, `fc-match`. |
| DejaVu and Liberation fonts, with fontconfig's own rules | Without fonts R's graphics devices fail or draw empty boxes; the rules map `sans`, `serif` and `monospace` to real fonts. |
| `/tmp` (mode 1777) and `/work` | The container may run as any user id. |

Its environment:

| Variable | Value and reason |
|---|---|
| `LANG`, `LC_ALL`, `LOCALE_ARCHIVE` | The shell's UTF-8 locale. |
| `TMPDIR` | `/tmp` (bind a job's local scratch there on a cluster). |
| `OMP_NUM_THREADS` | `1`: the pipeline is parallel through its workers; threads inside each worker would oversubscribe the cores. |
| `R_LIBS_USER` | Disabled, as in the shell. |
| `R_ENVIRON_USER`, `R_PROFILE_USER` | `/dev/null`. Apptainer mounts the home directory, and cluster users often set `R_LIBS_USER` in `~/.Renviron` for the site's own R; those packages would come before the image's. |
| `FONTCONFIG_FILE`, `XDG_CACHE_HOME` | The font configuration, and a writable cache in `/tmp`. |
| `SSL_CERT_FILE` | The CA bundle, for every program. |
| `QUARTO_R` | The R wrapper with the project's packages. Otherwise nixpkgs' Quarto runs notebooks with its own R, which lacks them. |

The working directory is `/work`, and the default command is
`Rscript -e 'targets::tar_make()'`.

The image is large: about 3.4 GB of content (6.9 GB as unpacked in docker).
Most of it is the R closure (about 2.1 GiB) and Quarto's closure (about
2.8 GiB, with its own R wrapper, Python and Jupyter, deno and pandoc); the two
share part of it. Trimming it would mean overriding R or Quarto in
`default.nix`, which the shell shares; not done.

### Build and run (Linux, Docker or Podman)

```sh
nix-build container.nix -o result-image
docker load < result-image                 # or: podman load < result-image
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/work" <image>:latest   # tar_make()
docker run --rm -it -v "$PWD:/work" <image>:latest bash
```

`<image>` is the package name in lower case. `--user` makes the files the
pipeline writes yours instead of root's. Verified on x86_64 Linux with
docker 29.10: the pipeline ran, fonts resolved (`fc-match sans` gives DejaVu
Sans), a PNG plot rendered, and `quarto render` worked inside the image.

**Rebuild the image after every change to `default.nix`.** The archive
`result-image` is a release artefact worth keeping (see [sharing](sharing.md)).

### Reusing the targets store between the shell and the image

| Between | Result |
|---|---|
| x86_64-linux shell and the image | The same builds: a store made in the shell is valid in the image unchanged, and the other way round (verified: the image skipped every target the shell had built). |
| macOS (or aarch64-linux) shell and the image | The same package versions, but different builds. targets does not track package builds, so it treats the results as up to date, but floating-point results may differ in the last digits. |

When results must be bit-identical, run the whole pipeline in one place: the
image, or a Linux shell.

## Building the image on macOS

The image is for `x86_64-linux` (`container.nix` defaults `system` to it), so
a Mac needs a Linux builder that can build for x86_64. **None of these options
has been tested with this skill yet**; the macOS image build is a manual
release check.

| Option | Notes (checked against the projects' documentation, 2026-11-27) |
|---|---|
| Determinate Nix's Native Linux Builder | Documented as available to macOS users of Determinate Nix (3.8.4 and later) who are logged in to FlakeHub, using macOS's Virtualization framework, for ARM and x86 Linux. No configuration beyond that. |
| nixpkgs `darwin.linux-builder` (`nix run nixpkgs#darwin.linux-builder`, or nix-darwin's `nix.linux-builder`) | A NixOS VM used as a remote builder. It builds Linux for the host's architecture, so aarch64-linux on Apple Silicon, which is not enough for this image. Newer nixpkgs (not the 26.05 pin) has `darwin.linux-builder-vz`, which exposes Rosetta for x86_64-linux. Needs a `builders` line and a trusted user in `nix.conf`; see the nixpkgs manual. |
| A remote x86_64 Linux machine | Add it as a builder in `nix.conf`, or build on that machine (or in CI) and copy `result-image` back. |

With a builder set up, the command is the same: `nix-build container.nix -o
result-image`. An aarch64-linux image (`--argstr system aarch64-linux`) is
possible in principle but has not been tested.

## The hpc add-on (large only)

`compendium.py add PATH hpc [--profile generic-slurm|csc]` (or `new --size
large --addons hpc`) adds:

| File | What it does |
|---|---|
| `hpc/site.env.example` | The site profile: account, partition, resources, login host. Copy it to `hpc/site.env` (not tracked) and fill it in. |
| `hpc/build_sif.sh` | Converts the Nix image to an Apptainer image (`.sif`). |
| `hpc/check_image.sh` | Checks an image with this project: R starts, every package in DESCRIPTION loads, fonts resolve, the tests pass. |
| `hpc/submit.sh` | Submits the check job and the pipeline job with the profile's settings. |
| `hpc/check.sbatch`, `hpc/pipeline.sbatch` | The two SLURM jobs. Submit them through `submit.sh`. |
| `hpc/apptainer.sh` | Shared helpers, above all `compendium_binds`, which every job uses, so the check runs the image exactly as the pipeline does. |
| `hpc/sync.sh` | Copies code (and the store) between the computer and the cluster with rsync. |
| `hpc/logs/` | SLURM's job logs (not tracked). |
| `hpc/README.md` | The user's guide to all of this; point the user to it. |

Every script runs from the project root, and is written for bash 3.2 and
later (macOS ships 3.2 as `/bin/bash`).

### Apptainer is the common floor

HPC sites differ in schedulers, modules, file systems and policies, but most
can run an Apptainer image. That part is the same everywhere, and it is what
this skill tests: the image built from `default.nix`, converted with
`build_sif.sh`, run with `--cleanenv` and the binds of `compendium_binds`, and
checked by `check_image.sh` (see the verification table below for how far
each was run). Sites that still provide Singularity, Apptainer's predecessor,
have not been tested.

The SLURM scripts (`submit.sh`, `check.sbatch`, `pipeline.sbatch`) are a
starting point for one common setup, not part of that floor. On another
scheduler, or a site with other conventions, keep the image, `compendium_binds`,
`--cleanenv` and `check_image.sh`, and adapt only the job scripts. What a job
script must do: load the site's modules, run `check_image.sh` before the
pipeline, then `apptainer run --cleanenv` with the binds, passing
`COMPENDIUM_WORKERS` and `OMP_NUM_THREADS` so that workers x threads = the
job's cores.

### Site profiles

The profile is the only place for site-specific values. `#SBATCH` lines cannot
read variables, so `submit.sh` passes the profile's values to `sbatch` as
options. `hpc/site.env` is gitignored (it holds an account and a login host);
`hpc/site.env.example` is committed. `site.env` is not synced either: create it
on the computer and on the cluster. `submit.sh` and `sync.sh` refuse to run
while a value written `<like this>` is left (a `--dry-run` only warns).

| Key | Meaning | `generic-slurm` | `csc` (Roihu CPU nodes) |
|---|---|---|---|
| `SITE_ACCOUNT` | Billing account (`sbatch --account`); empty if the site has none | `<account>` | `project_<number>` |
| `SITE_PARTITION` | Partition; empty for the default | empty | `small` |
| `SITE_TIME` | Time limit per job | `04:00:00` | `12:00:00` |
| `SITE_CPUS` | Cores on the job's one node | `8` | `16` |
| `SITE_MEM` | Memory per job (`--mem`, per node) | `16G` | `32G` |
| `SITE_THREADS_PER_WORKER` | Threads per crew worker (`OMP_NUM_THREADS`) | `1` | `1` |
| `SITE_MAIL` | Address for end/fail mails; empty for none | empty | empty (Roihu sends no job mail yet) |
| `SITE_MODULES` | Modules to load before Apptainer | empty | empty (apptainer needs no module) |
| `SITE_TMP_VAR` | Name of the variable holding the job's local scratch; bound to `/tmp` | empty | `TMPDIR` |
| `SITE_BIND_CMD` | Command printing more directories to bind | empty | `csc-common-bind` |
| `SITE_DATA_DIR` | Directory holding `data/` on the cluster, bound to `/work/data`; empty to use `data/` in the project | empty | empty |
| `COMPENDIUM_SIF` | The Apptainer image; relative paths start at the project root | `<image>.sif` | `<image>.sif` |
| `SITE_HOST` | Login host for ssh | `<user>@<login-host>` | `<username>@roihu-cpu.csc.fi` |
| `SITE_REMOTE_DIR` | Project directory on the cluster, no spaces | `<remote-directory>/<package>` | `/scratch/project_<number>/<username>/<package>` |

The `csc` profile was checked against CSC's public documentation on
2026-11-27 (Puhti and Mahti were retired in 2026; Roihu's CPU nodes are x86_64
like the image, its GPU nodes are ARM and cannot run it). Its files under
`/scratch` are removed after 180 days without access, so keep code in git and
bring results back where the data allows. For another site, start from
`generic-slurm` and fill in values from the site's documentation; never guess
an account or host for the user.

### Once per cluster

1. `cp hpc/site.env.example hpc/site.env` and fill it in; copy it to the
   cluster once (it is not synced).
2. Create the parent of `SITE_REMOTE_DIR` on the cluster, then
   `bash hpc/sync.sh push`.
3. Put the data on the cluster yourself, following its access rules: build
   `data/` there, or point `SITE_DATA_DIR` at it.
4. Build the image where Nix runs (`nix-build container.nix -o result-image`)
   and convert it where Apptainer runs: `bash hpc/build_sif.sh result-image`.
   To convert on the cluster, copy the file the link points to
   (`rsync -L result-image <host>:<dir>/`). Repeat after every change to
   `default.nix`.

### Each run

```sh
bash hpc/sync.sh push                  # computer: the code to the cluster
bash hpc/submit.sh all --dry-run       # cluster: show the sbatch commands
bash hpc/submit.sh all                 # check job, then the pipeline if it passed
bash hpc/submit.sh pipeline alpha beta # or only these targets and what they need
bash hpc/sync.sh pull                  # computer: the code and the store back
```

- `submit.sh all` submits the check job, then the pipeline job with
  `--dependency=afterok:<check job>` and `--kill-on-invalid-dep=yes`, so a
  failed check cancels the pipeline instead of leaving it pending.
- Both jobs get the same resources, one node and one task. Logs go to
  `hpc/logs/<job name>-<job id>.out`.
- The pipeline job runs `SLURM_CPUS_PER_TASK / SITE_THREADS_PER_WORKER` crew
  workers (`COMPENDIUM_WORKERS`) with `OMP_NUM_THREADS=SITE_THREADS_PER_WORKER`.
- A job that hits its time limit loses only the targets that were running;
  submitting again resumes from the store.
- Target names are passed bare (`tar_make(names = c(alpha, beta))`), because
  the image's Apptainer run script strips quotes from its arguments. Only plain
  names are accepted.
- `COMPENDIUM_DRY_RUN=1` makes `pipeline.sbatch` print its commands.

### Apptainer rules

- `build_sif.sh` unpacks Nix's gzip-compressed docker archive before
  `apptainer build` (older Apptainer releases could not read compressed
  archives). It needs free space under `$TMPDIR` for the unpacked image, and
  `apptainer build` about as much again (`APPTAINER_TMPDIR` if set). It refuses
  to overwrite an existing `.sif`.
- **Always run with `--cleanenv`**, so variables from the host (`R_LIBS`,
  `LD_LIBRARY_PATH` from loaded modules) cannot reach R in the container. Pass
  what the container needs with `--env`.
- Bind through `compendium_binds` (in `hpc/apptainer.sh`), never by hand:
  the project at `/work`; the job's local scratch (`${!SITE_TMP_VAR}`) at
  `/tmp` when set; the output of `SITE_BIND_CMD`; `SITE_DATA_DIR` at
  `/work/data` (it creates an empty `data/` as the mount point).
- `apptainer --bind` splits at `:` and `,`, so a path containing them cannot be
  bound. Use a symbolic link without them.

By hand, for example in an interactive job:

```sh
. hpc/site.env
. hpc/apptainer.sh
compendium_binds "$PWD"
apptainer run  --cleanenv "${COMPENDIUM_BINDS[@]}" --pwd /work "$COMPENDIUM_SIF"   # tar_make()
apptainer exec --cleanenv "${COMPENDIUM_BINDS[@]}" --pwd /work "$COMPENDIUM_SIF" R
```

### Sync: what moves, and what never does

| Command | Moves |
|---|---|
| `sync.sh push` | The code, computer to cluster. |
| `sync.sh push --with-store` | The code, then the store mirrored to the cluster (replacing the cluster's), after a warning. |
| `sync.sh pull` | The code, then the store mirrored back (replacing the local one). |
| `sync.sh pull --code-only` | The code only. |
| `--with-data` (either direction) | Also all of `data/` and `data-raw/`. Refused unless `COMPENDIUM_SYNC_DATA=yes` is also set; prints a warning. |
| `--dry-run` | Prints the rsync commands instead. |

- **Data files stay behind by default**: all of `data/`, and everything in
  `data-raw/` except the files git tracks there (`*.R`, `README.md`,
  `MANIFEST*`), so the scripts reach the cluster but raw data does not.
- **The store holds every target's value**, including the data read into the
  pipeline (the `dataset` target is a copy of `data/dataset.rds`) and
  everything derived from it. So `pull` brings data-derived values to the
  computer. When data must not leave the cluster, use `pull --code-only` and
  render the notebooks on the cluster, in an interactive job:

  ```sh
  . hpc/site.env; . hpc/apptainer.sh; compendium_binds "$PWD"
  apptainer exec --cleanenv "${COMPENDIUM_BINDS[@]}" --pwd /work/analysis \
    "$COMPENDIUM_SIF" quarto render results.qmd
  ```

- The store moves as a unit: a separate rsync of `_targets/` with `--delete`,
  never `--update`, because a store that mixed objects from two runs would no
  longer match its own records. The sync assumes the store is `_targets/`.
- The code copy never deletes, and `--update` keeps files that are newer on
  the receiving side. It always leaves out `/.git/`, `/_targets/` (copied
  separately), `/result`, `/result-*`, `*.sif`, `/.direnv/`, `/hpc/site.env`,
  and rendered output (`analysis/` and `manuscript/` html, pdf, docx,
  `*_files/`, `_freeze/`, `.quarto/`), which can show individual-level data.

**The agent asks the user before any data moves**: before a default `pull`
(it brings the store, and the data in it, back; offer `pull --code-only`), and
before using `--with-data` or `push --with-store`. It reminds them to check the
data's access rules.

## What has and has not been verified

| Item | Status |
|---|---|
| `nix-build container.nix`, docker run, store reuse, fonts, Quarto in the image | Verified on x86_64 Linux. |
| `hpc/build_sif.sh` (image to `.sif`) | Verified locally with Apptainer 1.5.5. |
| `hpc/check_image.sh`, `apptainer run` and `exec` | **Not verified locally**: the test host blocks unprivileged user namespaces (see Troubleshooting). The skill repository's end-to-end CI job is the test of record. |
| `submit.sh`, `pipeline.sbatch` | Dry-run output tested, shellcheck-clean. No real SLURM queue was used. |
| `sync.sh` | Tested with real rsync between local folders (push, pull, `--code-only`, `--with-store`, `data/` as a link) with rsync 3 on Linux. The skill repository's macOS CI job runs the same test with macOS's own `/usr/bin/rsync` (openrsync); it has not run on GitHub yet. Not run against a real cluster. |
| bash 3.2 | The scripts avoid bash 4 features and are checked statically. The macOS CI job runs the script tests under `/bin/bash` 3.2; it has not run on GitHub yet. |
| CSC side (`csc-common-bind` output, binds) | Not run on CSC. |

## Troubleshooting

**`build_sif.sh` works, but running the image fails with `setgroups` or
`user namespace mappings` errors.** Apptainer without its setuid helper (as
installed by Nix) runs containers in an unprivileged user namespace, which some
Linux systems block: Ubuntu 23.10 and later do so through AppArmor
(`kernel.apparmor_restrict_unprivileged_userns = 1`). Converting needs no user
namespace, so `build_sif.sh` still works, while `check_image.sh`, `apptainer
run` and `exec` fail with (Apptainer 1.5):

```
ERROR  : Could not write info to setgroups: Permission denied
ERROR  : Error while waiting event for user namespace mappings: no event received
```

`unshare -Urm true` fails the same way (`write failed /proc/self/uid_map:
Operation not permitted`). On one's own computer, either allow unprivileged
user namespaces (`sudo sysctl kernel.apparmor_restrict_unprivileged_userns=0`,
until the next reboot) or give apptainer an AppArmor profile that allows them.
This is the user's decision; the agent does not change system settings. HPC
systems normally run Apptainer setuid or with user namespaces enabled; if not,
the site's support can help.

**`apptainer build` stops with "no space left on device", or warns that
`/tmp` has the `nodev` option.** Point `TMPDIR` or `APPTAINER_TMPDIR` at a disk
with a few times the image's size free; on a cluster, a local disk rather than
a shared file system.

**A path with `:` or `,` cannot be mounted.** Use a symbolic link without them,
or move the project.

**`sync.sh` stops with "this rsync ... cannot run the options".** Before
copying, `sync.sh` tries its rsync options on two empty folders. macOS 15.4
and later ship openrsync as `/usr/bin/rsync`, which has them all; other
openrsync builds lack `--update`. Run the script with Nix's rsync instead:
`nix-shell -p rsync --run "bash hpc/sync.sh push"` (or, with flakes enabled,
`nix shell nixpkgs#rsync --command bash hpc/sync.sh push`).

**Packages missing inside the image but present in the shell.** Rebuild the
image after the last `default.nix` change, and convert it again.
