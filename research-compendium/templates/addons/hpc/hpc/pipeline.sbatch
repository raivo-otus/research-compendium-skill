#!/bin/bash
#SBATCH --nodes=1
#SBATCH --ntasks=1
# shellcheck source-path=SCRIPTDIR
#
# The pipeline job: targets::tar_make() inside the Apptainer image, on one
# node. Submit it with
#   bash hpc/submit.sh pipeline [TARGET...]
# which adds the site's account, partition, time, cores and memory from
# hpc/site.env. Without target names every outdated target is built; with
# names, only those and what they depend on.
#
# One node and one task, because crew's local workers are processes on this
# node. A job that reaches its time limit loses only the targets that were
# running: finished targets are in the store, so submitting again resumes.
#
# COMPENDIUM_DRY_RUN=1 prints the commands instead of running them.
set -euo pipefail
# Arrays are expanded as ${a[@]+"${a[@]}"} for bash 3.2 (see hpc/apptainer.sh).

# sbatch runs a copy of this script, so it cannot find hpc/ next to itself;
# hpc/submit.sh starts the job in the project root (--chdir).
if [ ! -f hpc/apptainer.sh ]; then
  echo "error: start this job in the project root: bash hpc/submit.sh pipeline" >&2
  exit 2
fi
if [ -f hpc/site.env ]; then
  # shellcheck source=/dev/null
  . hpc/site.env
fi
# shellcheck source=apptainer.sh
. hpc/apptainer.sh

run() {
  if [ "${COMPENDIUM_DRY_RUN:-0}" = 1 ]; then compendium_show "$@"; else "$@"; fi
}

# Target names end up in R code: plain names only.
name_re='^[A-Za-z.][A-Za-z0-9._]*$'
for t in "$@"; do
  if ! [[ $t =~ $name_re ]]; then
    echo "error: '$t' is not a target name" >&2
    exit 2
  fi
done

modules=()
read -r -a modules <<< "${SITE_MODULES:-}"
if [ ${#modules[@]} -gt 0 ]; then
  run module load ${modules[@]+"${modules[@]}"}
fi

# workers x threads per worker = the cores of the job. One BLAS/OpenMP
# thread per worker by default: the parallelism comes from the workers, and
# threads inside every worker on top would oversubscribe the cores.
cores=${SLURM_CPUS_PER_TASK:-1}
threads=${SITE_THREADS_PER_WORKER:-1}
for n in "$cores" "$threads"; do
  case $n in
    "" | *[!0-9]* | 0*)
      echo "error: core and thread counts must be whole numbers of at least 1, got '$n'" >&2
      exit 2
      ;;
  esac
done
workers=$((cores / threads))
if [ "$workers" -lt 1 ]; then workers=1; fi

sif=${COMPENDIUM_SIF:-}
if [ -z "$sif" ]; then
  echo "error: COMPENDIUM_SIF is not set; copy hpc/site.env.example to hpc/site.env" >&2
  exit 2
fi
if [ "${COMPENDIUM_DRY_RUN:-0}" != 1 ] && [ ! -f "$sif" ]; then
  echo "error: the image $sif does not exist; build it with bash hpc/build_sif.sh" >&2
  exit 2
fi

compendium_binds "$PWD"
cmd=(apptainer run --cleanenv ${COMPENDIUM_BINDS[@]+"${COMPENDIUM_BINDS[@]}"} --pwd /work
  --env "COMPENDIUM_WORKERS=$workers" --env "OMP_NUM_THREADS=$threads" "$sif")
# Without arguments the image runs its default command, targets::tar_make().
# Target names go in bare (tar_make() selects them like dplyr::select()):
# the image's run script passes arguments through sh inside double quotes,
# which would strip quotes around strings.
if [ $# -gt 0 ]; then
  names=""
  for t in "$@"; do names="$names${names:+, }$t"; done
  cmd+=(Rscript -e "targets::tar_make(names = c($names))")
fi

echo "pipeline: $workers workers x $threads threads on $cores cores, image $sif"
run ${cmd[@]+"${cmd[@]}"}
