# Running the pipeline on a SLURM cluster

The scripts here run this compendium's pipeline on a SLURM cluster, inside
the container image built from `container.nix`, converted for
[Apptainer](https://apptainer.org/). The image holds the software only. The
project folder (code, `data/` and the targets store) is mounted at `/work`
when a job runs, so data never goes into an image.

| File | What it does |
|---|---|
| `site.env.example` | Settings for one cluster: account, partition, resources, login host. Copy it to `site.env` (not tracked by git) and fill it in. |
| `build_sif.sh` | Converts the Nix-built image to an Apptainer image (`.sif`). |
| `check_image.sh` | Checks an image with this project: R starts, the packages load, fonts resolve, the tests pass. |
| `submit.sh` | Submits the check job and the pipeline job with the settings of `site.env`. |
| `check.sbatch`, `pipeline.sbatch` | The two SLURM jobs. Use `submit.sh` rather than calling `sbatch` on them directly. |
| `apptainer.sh` | Shared helpers: the bind mounts every job uses, so the check runs the image exactly as the pipeline does. |
| `sync.sh` | Copies the code to the cluster, and the code and the targets store back, with rsync. Data files stay behind unless you pass `--with-data` (but see [What the store holds](#what-the-store-holds)). |
| `logs/` | SLURM's job logs (not tracked). |

Run every command from the project root.

## Once per cluster

1. **Settings.** `cp hpc/site.env.example hpc/site.env` and replace every
   value written `<like this>`. The comments in the file explain each one.
   `site.env` stays out of git and out of `sync.sh`, so make it on the
   cluster too (copy it there once, for example with `scp`).
2. **Project directory.** Create the parent of `SITE_REMOTE_DIR` on the
   cluster (`ssh <host> mkdir -p <parent>`), then copy the project:
   `bash hpc/sync.sh push`.
3. **Data.** Put the data on the cluster yourself, as its access rules
   allow. Either build `data/` inside the project directory there, or point
   `SITE_DATA_DIR` at a directory that holds it, which jobs mount at
   `/work/data`. `sync.sh` copies the scripts in `data-raw/` (the files git
   tracks there), but not `data/` or the raw files, unless you pass
   `--with-data` and set `COMPENDIUM_SYNC_DATA=yes`.
4. **Image.** Build it where Nix runs: `nix-build container.nix -o result-image`
   (on macOS this needs a Linux builder). Then convert it where Apptainer
   runs, either on your computer (then copy the `.sif` to the cluster) or on
   the cluster after copying the image file there (`rsync -L result-image
   <host>:<dir>/`; `-L` copies the file the link points to):

   ```sh
   bash hpc/build_sif.sh result-image      # writes COMPENDIUM_SIF, by default <name>.sif
   bash hpc/check_image.sh <name>.sif      # optional here: the check job runs it too
   ```

   Rebuild and convert the image after every change to `default.nix`.

## Each run

```sh
bash hpc/sync.sh push                  # on your computer: the code to the cluster
bash hpc/submit.sh all --dry-run       # on the cluster: show the sbatch commands
bash hpc/submit.sh all                 # check job, then the pipeline if the check passed
bash hpc/submit.sh pipeline TARGET...  # or: only these targets and what they need
squeue --me                            # follow the jobs; logs are in hpc/logs/
bash hpc/sync.sh pull                  # on your computer: the code and the store back
```

Then read the results in the notebooks with `targets::tar_read()`, as usual.
Add `--dry-run` to `sync.sh` to see the rsync commands first.
A job that runs out of time loses only the targets that were still running;
submit it again and it resumes from the store.

The pipeline job runs `targets::tar_make()` on one node with
`SITE_CPUS / SITE_THREADS_PER_WORKER` crew workers (`COMPENDIUM_WORKERS` in
`_targets.R`) and `OMP_NUM_THREADS=SITE_THREADS_PER_WORKER`, so that workers
x threads = cores. The worker count never changes a result, so changing it
reruns nothing.

### What the store holds

The targets store (`_targets/`) holds every target's value, including the
data the pipeline reads (the `dataset` target is a copy of
`data/dataset.rds`) and everything derived from it. So `sync.sh pull`
brings data-derived values to your computer. When data must not leave the
cluster, use `bash hpc/sync.sh pull --code-only` and render the notebooks
on the cluster, in an interactive job:

```sh
. hpc/site.env
. hpc/apptainer.sh
compendium_binds "$PWD"
apptainer exec --cleanenv "${COMPENDIUM_BINDS[@]}" --pwd /work/analysis \
  "$COMPENDIUM_SIF" quarto render results.qmd
```

The store moves as a whole: `pull` replaces your local store with the
cluster's, and `push` leaves the cluster's alone unless you pass
`--with-store`, which replaces it with yours. A store that mixed objects
from two runs would no longer match its own records.

### By hand

To run the image by hand, for example in an interactive job:

```sh
. hpc/site.env
. hpc/apptainer.sh
compendium_binds "$PWD"
apptainer run --cleanenv "${COMPENDIUM_BINDS[@]}" --pwd /work "$COMPENDIUM_SIF"   # tar_make()
apptainer exec --cleanenv "${COMPENDIUM_BINDS[@]}" --pwd /work "$COMPENDIUM_SIF" R
```

Always pass `--cleanenv`: without it, variables from the host (such as
`R_LIBS` or `LD_LIBRARY_PATH` set by loaded modules) reach R inside the
container. Apptainer also mounts your home directory, so the image tells R
to skip `~/.Renviron` and `~/.Rprofile`: settings you made there for the
cluster's own R do not apply inside the container.

## Troubleshooting

**`build_sif.sh` works, but running the image fails with `setgroups` or
`user namespace mappings` errors.** Apptainer without its setuid helper (as
installed by Nix, for example) runs containers in an unprivileged user
namespace. Some Linux systems block those: Ubuntu 23.10 and later do so
through AppArmor (`kernel.apparmor_restrict_unprivileged_userns = 1`).
Converting the image does not need one, so `build_sif.sh` still works;
`check_image.sh`, `apptainer run` and `apptainer exec` fail with (Apptainer
1.5):

```
ERROR  : Could not write info to setgroups: Permission denied
ERROR  : Error while waiting event for user namespace mappings: no event received
```

`unshare -Urm true` fails the same way (`write failed /proc/self/uid_map:
Operation not permitted`). On your own computer, either allow unprivileged
user namespaces (`sudo sysctl kernel.apparmor_restrict_unprivileged_userns=0`,
until the next reboot) or give apptainer an AppArmor profile that allows
them. HPC systems normally run Apptainer setuid or with user namespaces
enabled, so this does not come up there; if it does, ask the site's
support.

**`apptainer build` stops with "no space left on device".** It unpacks the
image under `$TMPDIR` (or `APPTAINER_TMPDIR`). Point that at a disk with a
few times the image's size free; on a cluster, the job's or login node's
local disk rather than a shared file system.

**A path with `:` or `,` cannot be mounted.** Apptainer's `--bind` splits
at those characters. Use a symbolic link without them, or move the project.
