#!/usr/bin/env bash
# Install the research-compendium Agent Skill into a skills folder.
#
#   bash install.sh [--force] [DEST]
#
# Copies research-compendium/ (next to this script) to DEST/research-compendium
# and records the copy's sha256 fingerprint in DEST/.research-compendium-deploy.
# DEST defaults to ~/.claude/skills (Claude Code, user level); see README.md for
# other harnesses.
#
# A later install first checks the installed copy against that record. If any
# file was changed, added or removed there since, it lists them and stops with
# exit status 1, so local edits are not lost; --force replaces the copy anyway.
# A copy with no record (installed by hand) is treated the same way.
# __pycache__ folders and .DS_Store files are neither copied nor fingerprinted.
#
# Exit status: 0 installed, 1 refused (local changes), 2 usage error.
set -euo pipefail

name=research-compendium
src_root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
src=$src_root/$name

usage() {
  echo "usage: bash install.sh [--force] [DEST]"
  echo "  DEST     skills folder to install into (default: ~/.claude/skills)"
  echo "  --force  replace the installed copy even if it was changed locally"
}

force=0
dest=""
while [ $# -gt 0 ]; do
  case $1 in
    --force) force=1; shift ;;
    -h|--help) usage; exit 0 ;;
    --) shift; break ;;
    -*) echo "install.sh: unknown option: $1" >&2; usage >&2; exit 2 ;;
    *)
      [ -z "$dest" ] || { echo "install.sh: more than one DEST given" >&2; usage >&2; exit 2; }
      dest=$1; shift ;;
  esac
done
if [ $# -gt 0 ]; then
  [ -z "$dest" ] && [ $# -eq 1 ] || { echo "install.sh: more than one DEST given" >&2; usage >&2; exit 2; }
  dest=$1
fi
[ -n "$dest" ] || dest="${HOME:?HOME is not set}/.claude/skills"

[ -f "$src/SKILL.md" ] || { echo "install.sh: no $name/SKILL.md next to this script" >&2; exit 2; }

# The sha256 command: sha256sum on Linux, shasum on macOS. Both print
# "HASH  NAME" per file, and hash stdin when given no file.
if command -v sha256sum >/dev/null 2>&1; then
  sha256=(sha256sum)
elif command -v shasum >/dev/null 2>&1; then
  sha256=(shasum -a 256)
else
  echo "install.sh: needs sha256sum or shasum" >&2
  exit 2
fi

# list_files DIR: the files to copy and fingerprint, as ./relative paths, sorted
# bytewise so the list is the same on every system.
list_files() {
  (cd "$1" && find . -type d -name __pycache__ -prune -o -type f ! -name .DS_Store -print) |
    LC_ALL=C sort
}

# file_hashes DIR: one "HASH  ./path" line per file, in list_files order.
file_hashes() {
  local dir=$1 list
  list=$(list_files "$dir")
  [ -n "$list" ] || return 0
  printf '%s\n' "$list" | tr '\n' '\0' | (cd "$dir" && xargs -0 "${sha256[@]}")
}

# tree_hash: sha256 of the file_hashes lines on stdin.
tree_hash() {
  "${sha256[@]}" | cut -c1-64
}

installed=$dest/$name
record=$dest/.$name-deploy
work=$(mktemp -d "${TMPDIR:-/tmp}/install-$name.XXXXXX")
stage=""
cleanup() {
  rm -rf "$work"
  if [ -n "$stage" ]; then rm -rf "$stage"; fi
}
trap cleanup EXIT

# Is the installed copy still what the last install wrote?
if [ -e "$installed" ] && [ "$force" -eq 0 ]; then
  if [ ! -f "$record" ]; then
    echo "install.sh: $installed exists, but there is no $record:" >&2
    echo "  it was not installed by this script, or the record was removed." >&2
    echo "  Move it away, or rerun with --force to replace it." >&2
    exit 1
  fi
  grep -v -e '^#' -e '^tree ' "$record" > "$work/recorded"
  file_hashes "$installed" > "$work/current"
  recorded_tree=$(sed -n 's/^tree //p' "$record")
  current_tree=$(tree_hash < "$work/current")
  if [ "$recorded_tree" != "$current_tree" ]; then
    echo "install.sh: $installed was changed since it was installed:" >&2
    # Lines are "HASH  ./path": the hash is 64 characters, the path starts at 67.
    awk '
      FNR == NR { old[substr($0, 67)] = substr($0, 1, 64); next }
      {
        path = substr($0, 67); seen[path] = 1
        if (!(path in old)) print "  added:    " substr(path, 3)
        else if (old[path] != substr($0, 1, 64)) print "  modified: " substr(path, 3)
      }
      END { for (path in old) if (!(path in seen)) print "  removed:  " substr(path, 3) }
    ' "$work/recorded" "$work/current" | LC_ALL=C sort -k2 >&2
    echo "  Keep your changes elsewhere, or rerun with --force to replace them." >&2
    exit 1
  fi
fi

# Copy into a staging folder next to the target, then swap it in.
mkdir -p "$dest"
stage=$(mktemp -d "$dest/.$name.new.XXXXXX")
list_files "$src" | while IFS= read -r f; do
  mkdir -p "$stage/$(dirname "$f")"
  cp -p "$src/$f" "$stage/$f"
done
chmod 755 "$stage"

file_hashes "$stage" > "$work/staged"
staged_tree=$(tree_hash < "$work/staged")
source_tree=$(file_hashes "$src" | tree_hash)
if [ "$staged_tree" != "$source_tree" ]; then
  echo "install.sh: the copy does not match $src (was it changing?); nothing installed" >&2
  exit 2
fi

{
  echo "# $name deploy record, written by install.sh. Do not edit."
  echo "tree $staged_tree"
  cat "$work/staged"
} > "$work/record"

rm -rf "$installed"
mv "$stage" "$installed"
stage=""
mv "$work/record" "$record"

echo "installed $name to $installed"
echo "fingerprint $staged_tree (recorded in $record)"
