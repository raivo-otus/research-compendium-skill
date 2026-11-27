#!/usr/bin/env bash
# shellcheck source-path=SCRIPTDIR
# Copy this project between your computer and the cluster with rsync:
#
#   bash hpc/sync.sh push [--dry-run]   this computer -> SITE_HOST:SITE_REMOTE_DIR
#   bash hpc/sync.sh pull [--dry-run]   SITE_HOST:SITE_REMOTE_DIR -> this computer
#
# It copies the code and the targets store (_targets/), so results computed
# on the cluster come back with pull. --dry-run prints the rsync command
# instead of running it.
#
# Data is never copied by default: data/ and data-raw/ are left out both
# ways. A wrong default could put individual-level data on a system where it
# may not be stored, or bring it back to a laptop. Place the data on the
# cluster yourself, as its access rules allow (SITE_DATA_DIR in hpc/site.env
# mounts it at /work/data). --with-data copies data/ and data-raw/ as well,
# only after a warning and only when COMPENDIUM_SYNC_DATA=yes is also set.
#
# Also always left out:
#   /.git/              the cluster copy is a working copy, not a clone, and
#                       pull must never overwrite your local git history
#   /result /result-*   Nix build links and Apptainer images: large, and
#   *.sif               copied on purpose (see hpc/README.md)
#   /.direnv/           direnv's cache on this computer
#   /hpc/site.env       each side keeps its own settings
# rsync never deletes anything here, and --update keeps files that are newer
# on the receiving side, so pull does not undo edits made since the push.
set -euo pipefail
# Arrays are expanded as ${a[@]+"${a[@]}"} for bash 3.2 (see hpc/apptainer.sh).

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
# shellcheck source=apptainer.sh
. "$root/hpc/apptainer.sh"

usage() {
  echo "usage: bash hpc/sync.sh {push|pull} [--with-data] [--dry-run]"
}

die() {
  echo "error: $*" >&2
  exit 2
}

direction="" dry_run=0 with_data=0
for arg in "$@"; do
  case $arg in
    --dry-run) dry_run=1 ;;
    --with-data) with_data=1 ;;
    -h | --help) usage; exit 0 ;;
    push | pull)
      [ -z "$direction" ] || die "give push or pull once"
      direction=$arg
      ;;
    *) usage >&2; die "unknown argument $arg" ;;
  esac
done
[ -n "$direction" ] || { usage >&2; exit 2; }

if [ "$with_data" = 1 ]; then
  echo "WARNING: --with-data copies data/ and data-raw/ too. Do it only if the" \
    "data's access rules allow it to be stored at the destination." >&2
  if [ "${COMPENDIUM_SYNC_DATA:-}" != yes ]; then
    die "to confirm, run again with COMPENDIUM_SYNC_DATA=yes set"
  fi
fi

site=$root/hpc/site.env
[ -f "$site" ] || die "$site not found. Copy hpc/site.env.example to hpc/site.env" \
  "and fill in SITE_HOST and SITE_REMOTE_DIR."
# shellcheck source=/dev/null
. "$site"
[ -n "${SITE_HOST:-}" ] || die "SITE_HOST is empty in hpc/site.env"
[ -n "${SITE_REMOTE_DIR:-}" ] || die "SITE_REMOTE_DIR is empty in hpc/site.env"
left=$(compendium_placeholders SITE_HOST SITE_REMOTE_DIR)
if [ -n "$left" ]; then
  if [ "$dry_run" = 1 ]; then
    echo "warning: hpc/site.env still has placeholder values in: $left" >&2
  else
    die "hpc/site.env still has placeholder values in: $left. Fill them in first."
  fi
fi
# The remote path goes through the remote shell, where a space splits it.
case $SITE_REMOTE_DIR in
  *[[:space:]]*) die "SITE_REMOTE_DIR must not contain spaces: $SITE_REMOTE_DIR" ;;
esac

excludes=(--exclude=/.git/ --exclude=/result "--exclude=/result-*" "--exclude=*.sif"
  --exclude=/.direnv/ --exclude=/hpc/site.env)
if [ "$with_data" = 0 ]; then
  excludes=(--exclude=/data/ --exclude=/data-raw/ ${excludes[@]+"${excludes[@]}"})
fi

remote=$SITE_HOST:$SITE_REMOTE_DIR/
if [ "$direction" = push ]; then
  cmd=(rsync -av --update ${excludes[@]+"${excludes[@]}"} "$root/" "$remote")
else
  cmd=(rsync -av --update ${excludes[@]+"${excludes[@]}"} "$remote" "$root/")
fi

if [ "$dry_run" = 1 ]; then
  compendium_show ${cmd[@]+"${cmd[@]}"}
else
  command -v rsync >/dev/null 2>&1 || die "rsync not found"
  ${cmd[@]+"${cmd[@]}"}
fi
