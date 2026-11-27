#!/bin/bash
#SBATCH --nodes=1
#SBATCH --ntasks=1
#
# The check job: on a compute node, before the pipeline runs there, check
# that the image starts, every package in DESCRIPTION loads, fonts resolve
# and the tests pass (hpc/check_image.sh). Submit it with
#   bash hpc/submit.sh check     # or: all, which runs the pipeline after it
# A login node can differ from the compute nodes (CPU, mounted file systems,
# modules), so the check runs where the pipeline will.
set -euo pipefail
# Arrays are expanded as ${a[@]+"${a[@]}"} for bash 3.2 (see hpc/apptainer.sh).

# sbatch runs a copy of this script, so it cannot find hpc/ next to itself;
# hpc/submit.sh starts the job in the project root (--chdir).
if [ ! -f hpc/check_image.sh ]; then
  echo "error: start this job in the project root: bash hpc/submit.sh check" >&2
  exit 2
fi
if [ -f hpc/site.env ]; then
  # shellcheck source=/dev/null
  . hpc/site.env
fi
modules=()
read -r -a modules <<< "${SITE_MODULES:-}"
if [ ${#modules[@]} -gt 0 ]; then
  module load ${modules[@]+"${modules[@]}"}
fi
if [ -z "${COMPENDIUM_SIF:-}" ]; then
  echo "error: COMPENDIUM_SIF is not set; copy hpc/site.env.example to hpc/site.env" >&2
  exit 2
fi

exec bash hpc/check_image.sh "$COMPENDIUM_SIF"
