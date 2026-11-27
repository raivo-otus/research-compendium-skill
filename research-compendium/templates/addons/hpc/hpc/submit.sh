#!/usr/bin/env bash
# shellcheck source-path=SCRIPTDIR
# Submit this project's jobs to SLURM with the settings in hpc/site.env. Run
# it on the cluster's login node:
#
#   bash hpc/submit.sh check                 the check job: the image starts,
#                                            the packages load, the tests pass
#   bash hpc/submit.sh pipeline [TARGET...]  the pipeline job: tar_make() for
#                                            every target, or the named ones
#   bash hpc/submit.sh all [TARGET...]       the check job, then the pipeline
#                                            job only if the check passed
#
# Add --dry-run to print the sbatch commands instead of submitting them.
#
# Why a wrapper: #SBATCH lines cannot read variables, so the site's account,
# partition, time, cores and memory are passed here as sbatch options. The
# job scripts keep only what is the same on every site.
set -euo pipefail
# Arrays are expanded as ${a[@]+"${a[@]}"} for bash 3.2 (see hpc/apptainer.sh).

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
# shellcheck source=apptainer.sh
. "$root/hpc/apptainer.sh"

usage() {
  echo "usage: bash hpc/submit.sh {check|pipeline|all} [TARGET...] [--dry-run]"
}

die() {
  echo "error: $*" >&2
  exit 2
}

mode="" dry_run=0
targets=()
for arg in "$@"; do
  case $arg in
    --dry-run) dry_run=1 ;;
    -h | --help) usage; exit 0 ;;
    -*) usage >&2; die "unknown option $arg" ;;
    *)
      if [ -z "$mode" ]; then mode=$arg; else targets+=("$arg"); fi
      ;;
  esac
done
case $mode in
  check | pipeline | all) ;;
  *) usage >&2; exit 2 ;;
esac
if [ "$mode" = check ] && [ ${#targets[@]} -gt 0 ]; then
  die "the check job takes no target names"
fi
# Target names end up in R code (tar_make(names = ...)): plain names only.
name_re='^[A-Za-z.][A-Za-z0-9._]*$'
for t in ${targets[@]+"${targets[@]}"}; do
  [[ $t =~ $name_re ]] || die "'$t' is not a target name"
done

site=$root/hpc/site.env
[ -f "$site" ] || die "$site not found. Copy hpc/site.env.example to hpc/site.env" \
  "and fill in your cluster's values."
# shellcheck source=/dev/null
. "$site"

left=$(compendium_placeholders SITE_ACCOUNT SITE_PARTITION SITE_TIME SITE_CPUS SITE_MEM \
  SITE_MAIL SITE_THREADS_PER_WORKER SITE_MODULES SITE_TMP_VAR SITE_BIND_CMD SITE_DATA_DIR \
  COMPENDIUM_SIF)
if [ -n "$left" ]; then
  if [ "$dry_run" = 1 ]; then
    echo "warning: hpc/site.env still has placeholder values in: $left" >&2
  else
    die "hpc/site.env still has placeholder values in: $left. Fill them in first."
  fi
fi

sif=${COMPENDIUM_SIF:-}
[ -n "$sif" ] || die "COMPENDIUM_SIF is empty in hpc/site.env"
cd "$root"
if [ "$dry_run" = 0 ]; then
  [ -f "$sif" ] || die "the image $sif does not exist. Build it with" \
    "bash hpc/build_sif.sh (see hpc/README.md)."
  command -v sbatch >/dev/null 2>&1 || die "sbatch not found: run this on the cluster's login node"
fi

# Both jobs get the same resources, so the check runs on the same kind of node
# as the pipeline. Empty settings are left to the site's defaults. Logs go to
# hpc/logs/ (not tracked), as <job name>-<job id>.out.
opts=(--chdir="$root" --output=hpc/logs/%x-%j.out)
add_opt() {
  if [ -n "$2" ]; then opts+=("$1=$2"); fi
}
add_opt --account "${SITE_ACCOUNT:-}"
add_opt --partition "${SITE_PARTITION:-}"
add_opt --time "${SITE_TIME:-}"
add_opt --cpus-per-task "${SITE_CPUS:-}"
add_opt --mem "${SITE_MEM:-}"
if [ -n "${SITE_MAIL:-}" ]; then
  opts+=(--mail-user="$SITE_MAIL" "--mail-type=END,FAIL")
fi

run() {
  if [ "$dry_run" = 1 ]; then compendium_show "$@"; else "$@"; fi
}

check_args=(${opts[@]+"${opts[@]}"} --job-name="{{package}}-check" hpc/check.sbatch)
pipeline_args=(${opts[@]+"${opts[@]}"} --job-name="{{package}}-pipeline")

case $mode in
  check)
    run sbatch ${check_args[@]+"${check_args[@]}"}
    ;;
  pipeline)
    run sbatch ${pipeline_args[@]+"${pipeline_args[@]}"} hpc/pipeline.sbatch \
      ${targets[@]+"${targets[@]}"}
    ;;
  all)
    # --parsable makes sbatch print only the job id ("id" or "id;cluster").
    if [ "$dry_run" = 1 ]; then
      compendium_show sbatch --parsable ${check_args[@]+"${check_args[@]}"}
      job="<check-job-id>"
    else
      job=$(sbatch --parsable ${check_args[@]+"${check_args[@]}"})
      job=${job%%;*}
      [[ $job =~ ^[0-9]+$ ]] || die "sbatch printed no job id: $job"
      echo "Submitted check job $job"
    fi
    # afterok: the pipeline starts only if the check job succeeded.
    # --kill-on-invalid-dep: if the check fails, SLURM cancels the pipeline
    # job instead of leaving it pending for ever.
    run sbatch ${pipeline_args[@]+"${pipeline_args[@]}"} --dependency=afterok:"$job" --kill-on-invalid-dep=yes \
      hpc/pipeline.sbatch ${targets[@]+"${targets[@]}"}
    ;;
esac
if [ "$dry_run" = 0 ]; then
  echo "Follow the jobs with: squeue --me; logs are in hpc/logs/"
fi
