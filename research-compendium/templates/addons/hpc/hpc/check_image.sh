#!/usr/bin/env bash
# shellcheck source-path=SCRIPTDIR
# Check an Apptainer image with this project before the pipeline relies on
# it: R starts, every package in DESCRIPTION (Imports and Suggests) loads,
# fonts resolve (R's graphics need them), and the tests pass when the project
# has tests/. The image runs exactly as in the pipeline job: --cleanenv and
# the binds from hpc/apptainer.sh.
#
#   bash hpc/check_image.sh SIF
#
# The check job (hpc/check.sbatch) runs it on a compute node. You can also
# run it wherever apptainer works, for example right after hpc/build_sif.sh.
# Every check runs; the exit status is 1 if any of them failed.
set -uo pipefail # no -e: run every check, then report
# Arrays are expanded as ${a[@]+"${a[@]}"} for bash 3.2 (see hpc/apptainer.sh).

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
if [ $# -ne 1 ]; then
  echo "usage: bash hpc/check_image.sh SIF" >&2
  exit 2
fi
sif=$1
if [ ! -f "$sif" ]; then
  echo "error: $sif not found" >&2
  exit 2
fi
if ! command -v apptainer >/dev/null 2>&1; then
  echo "error: apptainer not found (does your site need SITE_MODULES in hpc/site.env?)" >&2
  exit 2
fi
if [ -f "$root/hpc/site.env" ]; then
  # shellcheck source=/dev/null
  . "$root/hpc/site.env"
fi
# shellcheck source=apptainer.sh
. "$root/hpc/apptainer.sh"
compendium_binds "$root" || exit 2

in_image() {
  apptainer exec --cleanenv ${COMPENDIUM_BINDS[@]+"${COMPENDIUM_BINDS[@]}"} --pwd /work "$sif" "$@"
}

failed=0
check() { # check DESCRIPTION COMMAND [ARG...]
  local what=$1
  shift
  echo "--- $what"
  if "$@"; then
    echo "ok: $what"
  else
    echo "FAILED: $what"
    failed=$((failed + 1))
  fi
}

# Every package DESCRIPTION lists, without version requirements; R itself is
# not a package to load.
load_packages='d <- read.dcf("DESCRIPTION", fields = c("Imports", "Suggests"));
p <- trimws(sub("[(].*", "", unlist(strsplit(d[!is.na(d)], ","))));
p <- setdiff(p[nzchar(p)], "R");
bad <- p[!vapply(p, requireNamespace, logical(1), quietly = TRUE)];
if (length(bad)) stop("cannot load: ", paste(bad, collapse = ", "), call. = FALSE);
cat("loaded", length(p), "packages:", p, "\n")'

fonts() {
  local found
  found=$(in_image fc-match sans) || return 1
  echo "$found"
  [ -n "$found" ]
}

check "R starts" in_image Rscript -e 'cat(R.version.string, "\n")'
check "the packages in DESCRIPTION load" in_image Rscript -e "$load_packages"
check "fonts resolve (fc-match sans)" fonts
if [ -d "$root/tests" ]; then
  check "the tests pass (testthat::test_local())" in_image Rscript -e 'testthat::test_local()'
fi

if [ "$failed" -gt 0 ]; then
  echo "$failed check(s) failed"
  exit 1
fi
echo "all checks passed"
