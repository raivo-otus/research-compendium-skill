#!/usr/bin/env bash
# Convert the image that Nix builds into an Apptainer image (.sif):
#
#   nix-build container.nix -o result-image     # where Nix runs
#   bash hpc/build_sif.sh result-image [OUT.sif] # where apptainer runs
#
# OUT.sif defaults to COMPENDIUM_SIF from hpc/site.env, else {{image_name}}.sif
# in the project root. To convert on the cluster, copy the image file there
# first: result-image is a link, so use rsync -L or scp, which copy what it
# points to. The image holds software only, never data.
#
# Nix builds a gzip-compressed docker archive. Older Apptainer releases could
# not read compressed archives, so this script unpacks it first, into a
# temporary directory under $TMPDIR. That needs free space for the unpacked
# image, and apptainer build needs about as much again (also under $TMPDIR,
# or APPTAINER_TMPDIR when set).
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

die() {
  echo "error: $*" >&2
  exit 2
}

if [ $# -lt 1 ] || [ $# -gt 2 ]; then
  echo "usage: bash hpc/build_sif.sh IMAGE_TARBALL [OUT.sif]" >&2
  exit 2
fi
image=$1
[ -f "$image" ] || die "$image not found (build it with nix-build container.nix -o result-image)"
if [ $# -eq 2 ]; then
  out=$2
else
  if [ -f "$root/hpc/site.env" ]; then
    # shellcheck source=/dev/null
    . "$root/hpc/site.env"
  fi
  default_sif="{{image_name}}.sif"
  out=${COMPENDIUM_SIF:-$default_sif}
  case $out in
    /*) ;;
    *) out=$root/$out ;;
  esac
fi
# apptainer build asks before overwriting, which a batch job cannot answer.
[ ! -e "$out" ] || die "$out exists; remove it first or name another file"
command -v apptainer >/dev/null 2>&1 || die "apptainer not found (load its module first?)"

work=$(mktemp -d "${TMPDIR:-/tmp}/build_sif.XXXXXX")
trap 'rm -rf "$work"' EXIT
# The archive always goes to apptainer as $work/image.tar: docker-archive:
# references split at ':', which a project path may contain.
if [ "$(od -An -tx1 -N2 "$image" | tr -d ' \n')" = 1f8b ]; then
  echo "unpacking $image"
  gzip -dc "$image" > "$work/image.tar"
else
  ln -s "$(cd "$(dirname "$image")" && pwd)/$(basename "$image")" "$work/image.tar"
fi
apptainer build "$out" "docker-archive://$work/image.tar"
echo "built $out"
