#!/usr/bin/env bash
# shellcheck source-path=SCRIPTDIR
# Copy this project between your computer and the cluster with rsync:
#
#   bash hpc/sync.sh push [--with-store]   this computer -> SITE_HOST:SITE_REMOTE_DIR
#   bash hpc/sync.sh pull [--code-only]    SITE_HOST:SITE_REMOTE_DIR -> this computer
#
# push copies the code. pull copies the code and then the targets store
# (_targets/), so results computed on the cluster come back. --dry-run
# prints the rsync commands instead of running them.
#
# The store holds every target's value, including the data the pipeline
# reads (the dataset target is a copy of data/dataset.rds) and everything
# derived from it. When data must not leave the cluster, use
# `pull --code-only` and render the notebooks on the cluster.
#
# The store moves as a whole, mirrored with --delete: a store that mixed
# objects from two runs would no longer match its own records. pull replaces
# the local store with the cluster's; push --with-store replaces the
# cluster's with yours, after a warning.
#
# Data files are left out both ways: data/ (a folder, or a link to one on
# scratch storage, which would otherwise be copied as a link), and
# everything in data-raw/ except the files git tracks there (*.R,
# README.md, MANIFEST*), so the scripts that build data/ reach the cluster
# but raw data does not. A wrong default could put individual-level data
# on a system where it may not be stored, or bring it back to a laptop.
# Place the data on the cluster yourself, as its access rules allow
# (SITE_DATA_DIR in hpc/site.env mounts it at /work/data). --with-data
# copies data/ and data-raw/ completely, only after a warning and only when
# COMPENDIUM_SYNC_DATA=yes is also set.
#
# Also always left out of the code copy:
#   /.git/              the cluster copy is a working copy, not a clone, and
#                       pull must never overwrite your local git history
#   /_targets/          the store, copied separately as described above
#   /result /result-*   Nix build links and Apptainer images: large, and
#   *.sif               copied on purpose (see hpc/README.md)
#   /.direnv/           direnv's cache on this computer
#   /hpc/site.env       each side keeps its own settings
#   rendered notebooks and manuscripts (analysis/*.html, ..., _freeze/):
#                       like the store, they can show individual-level data,
#                       so they stay where they were rendered
# The code copy never deletes anything, and --update keeps files that are
# newer on the receiving side, so pull does not undo edits made since the
# push.
set -euo pipefail
# Arrays are expanded as ${a[@]+"${a[@]}"} for bash 3.2 (see hpc/apptainer.sh).

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
# shellcheck source=apptainer.sh
. "$root/hpc/apptainer.sh"

usage() {
  echo "usage: bash hpc/sync.sh push [--with-store] [--with-data] [--dry-run]"
  echo "       bash hpc/sync.sh pull [--code-only] [--with-data] [--dry-run]"
}

die() {
  echo "error: $*" >&2
  exit 2
}

direction="" dry_run=0 with_data=0 code_only=0 with_store=0
for arg in "$@"; do
  case $arg in
    --dry-run) dry_run=1 ;;
    --with-data) with_data=1 ;;
    --code-only) code_only=1 ;;
    --with-store) with_store=1 ;;
    -h | --help) usage; exit 0 ;;
    push | pull)
      [ -z "$direction" ] || die "give push or pull once"
      direction=$arg
      ;;
    *) usage >&2; die "unknown argument $arg" ;;
  esac
done
[ -n "$direction" ] || { usage >&2; exit 2; }
if [ "$code_only" = 1 ] && [ "$direction" != pull ]; then
  die "--code-only applies to pull; push copies only the code anyway"
fi
if [ "$with_store" = 1 ] && [ "$direction" != push ]; then
  die "--with-store applies to push; pull copies the store unless --code-only is given"
fi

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
if [ "$with_store" = 1 ] && [ ! -d "$root/_targets" ]; then
  die "there is no store (_targets/) here to push"
fi

rules=(--exclude=/.git/ --exclude=/_targets/ --exclude=/result "--exclude=/result-*"
  "--exclude=*.sif" --exclude=/.direnv/ --exclude=/hpc/site.env)
for dir in analysis manuscript; do
  for pattern in "*.html" "*.pdf" "*.docx" "*_files/"; do
    rules+=("--exclude=/$dir/$pattern")
  done
done
rules+=(--exclude=_freeze/ --exclude=.quarto/)
if [ "$with_data" = 0 ]; then
  # rsync applies the first rule that matches, so the files git tracks in
  # data-raw/ are let in before the rest of data-raw/ is left out.
  rules=("--include=/data-raw/*.R" --include=/data-raw/README.md
    "--include=/data-raw/MANIFEST*" "--exclude=/data-raw/*" --exclude=/data
    ${rules[@]+"${rules[@]}"})
fi

run() {
  if [ "$dry_run" = 1 ]; then compendium_show "$@"; else "$@"; fi
}
# rsync implementations differ: macOS ships openrsync as /usr/bin/rsync
# (since macOS 15.4), which has every option used here, but other builds of
# openrsync lack --update. Try the options on two empty folders first, so a
# missing one stops the script before anything is copied.
check_rsync() {
  local probe err
  probe=$(mktemp -d "${TMPDIR:-/tmp}/sync.XXXXXX")
  mkdir "$probe/from" "$probe/to"
  if ! err=$(rsync -a --update --delete ${rules[@]+"${rules[@]}"} \
    "$probe/from/" "$probe/to/" 2>&1); then
    rm -rf "$probe"
    die "this rsync ($(rsync --version 2>&1 | head -n 1)) cannot run the options" \
      "hpc/sync.sh uses (-a --update --delete --include --exclude): ${err%%$'\n'*}." \
      "Use rsync 3 instead, for example: nix shell nixpkgs#rsync --command bash hpc/sync.sh ..."
  fi
  rm -rf "$probe"
}
if [ "$dry_run" = 0 ]; then
  command -v rsync >/dev/null 2>&1 || die "rsync not found"
  check_rsync
fi

remote=$SITE_HOST:$SITE_REMOTE_DIR
if [ "$direction" = push ]; then
  run rsync -av --update ${rules[@]+"${rules[@]}"} "$root/" "$remote/"
  if [ "$with_store" = 1 ]; then
    echo "WARNING: --with-store replaces the store on the cluster with this one:" \
      "targets built there and not here are deleted there. The store holds every" \
      "target's value, including data the pipeline read here." >&2
    run rsync -av --delete "$root/_targets/" "$remote/_targets/"
  fi
else
  run rsync -av --update ${rules[@]+"${rules[@]}"} "$remote/" "$root/"
  if [ "$code_only" = 0 ]; then
    echo "note: pull replaces the local store (_targets/) with the cluster's;" \
      "use --code-only to leave it, and the data in it, where it is." >&2
    run rsync -av --delete "$remote/_targets/" "$root/_targets/"
  fi
fi
