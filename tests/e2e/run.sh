#!/usr/bin/env bash
# End-to-end check of the research-compendium skill: scaffold compendia with
# the skill's CLI and run each of them for real, in its own Nix shell.
#
#   bash tests/e2e/run.sh [--stages a,b,...] [--scenarios x,y,...]
#
# Stages, in order:
#   scaffold   compendium.py new (or grow, in the grow chain); git init
#   shell      build the Nix shell (nix-shell --run "R --version")
#   data       Rscript data-raw/make_synthetic.R
#   tests      testthat::test_local()                         (medium, large)
#   check      R CMD build + R CMD check --no-manual          (medium, large)
#              no ERROR, no WARNING, NOTEs only from check-notes-allowlist.txt
#   pipeline   targets::tar_make()                            (large)
#   render     quarto render every analysis/ and manuscript/ notebook, from
#              its own folder; the demo's notebooks must show the PERMANOVA
#   audit      git add -A and commit (data must stay out), then
#              compendium.py audit: no error or warning
#   container  nix-build container.nix, then in docker or podman: R starts,
#              the DESCRIPTION packages load, fonts resolve, and the pipeline
#              finds the shell's store up to date              (large)
#              Runs on Linux, elsewhere only with E2E_CONTAINER=1.
#   apptainer  hpc/build_sif.sh, hpc/check_image.sh, then the pipeline with
#              apptainer run --cleanenv and the hpc/apptainer.sh binds
#              (the hpc scenario). Runs on Linux with E2E_APPTAINER=1; uses
#              apptainer from PATH, else from nixpkgs through nix shell.
#
# Scenarios: small, medium, large (skeletons), demo-small, demo-medium,
# demo-large, grow-small -> grow-medium -> grow-large (one project, grown in
# place), hpc (demo, large, every add-on).
#
# Work directory: ${E2E_WORKDIR:-e2e-work}/with space/ (relative to the
# repository root; the space is deliberate). The scaffold stage deletes and
# recreates a scenario's folder; without it, the other stages run on what is
# there. Logs go to <work>/logs/, the result table to <work>/results.txt.
# Exit status 1 when any cell failed.
#
# SC2329: the stages are called by name ("stage_$stage") in a child bash.
# shellcheck disable=SC2329
set -euo pipefail

repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
cli=$repo/research-compendium/scripts/compendium.py
allowlist=$repo/tests/e2e/check-notes-allowlist.txt

all_stages="scaffold shell data tests check pipeline render audit container apptainer"
all_scenarios="small medium large demo-small demo-medium demo-large grow-small grow-medium grow-large hpc"

usage() {
  echo "usage: bash tests/e2e/run.sh [--stages a,b,...] [--scenarios x,y,...]"
  echo "stages:    $all_stages"
  echo "scenarios: $all_scenarios"
}

# in_list WORD "LIST": is WORD one of the space-separated words in LIST?
in_list() {
  case " $2 " in *" $1 "*) return 0 ;; *) return 1 ;; esac
}

# pick "VALID" "COMMA,LIST" KIND: the comma list as words, each checked.
pick() {
  local valid=$1 given=$2 kind=$3 out="" word
  for word in ${given//,/ }; do
    in_list "$word" "$valid" || { echo "unknown $kind: $word" >&2; usage >&2; exit 2; }
    out="$out $word"
  done
  [ -n "$out" ] || { echo "no $kind given" >&2; exit 2; }
  echo "$out"
}

stages=$all_stages
scenarios=$all_scenarios
run_one=""
while [ $# -gt 0 ]; do
  case $1 in
    --stages) [ $# -ge 2 ] || { usage >&2; exit 2; }; stages=$(pick "$all_stages" "$2" stage); shift 2 ;;
    --stages=*) stages=$(pick "$all_stages" "${1#*=}" stage); shift ;;
    --scenarios) [ $# -ge 2 ] || { usage >&2; exit 2; }; scenarios=$(pick "$all_scenarios" "$2" scenario); shift 2 ;;
    --scenarios=*) scenarios=$(pick "$all_scenarios" "${1#*=}" scenario); shift ;;
    --run-one) [ $# -eq 3 ] || exit 2; run_one=$2 one_stage=$3; shift 3 ;; # internal, see below
    -h | --help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done

base=${E2E_WORKDIR:-e2e-work}
case $base in /*) ;; *) base=$repo/$base ;; esac
work="$base/with space"
logs="$work/logs"
mkdir -p "$logs"

os=$(uname -s)
container_on=0
if [ "$os" = Linux ] || [ "${E2E_CONTAINER:-0}" = 1 ]; then container_on=1; fi
apptainer_on=0
if [ "$os" = Linux ] && [ "${E2E_APPTAINER:-0}" = 1 ]; then apptainer_on=1; fi

# git without the user's identity, signing or hooks.
git_() {
  git -c user.name=e2e -c user.email=e2e@example.org -c commit.gpgsign=false \
    -c core.hooksPath=/dev/null "$@"
}

# in_shell DIR COMMAND: run COMMAND in the project's Nix shell. COMMAND gets
# paths through exported variables, never spliced into the string.
# The shell runs in the bash of the project's pinned nixpkgs: without
# <nixpkgs> on NIX_PATH nix-shell takes the machine's bash, and nixpkgs
# refuses macOS's bash 3.2. NIX_BUILD_SHELL, when set, overrides it.
in_shell() {
  local bash_dir
  (
    cd "$1" || exit
    if [ -z "${NIX_BUILD_SHELL:-}" ]; then
      bash_dir=$(nix-build default.nix -A pkgs.bashInteractive --no-out-link) || exit
      export NIX_BUILD_SHELL=$bash_dir/bin/bash
    fi
    nix-shell --run "$2"
  )
}

# --- scenario properties ----------------------------------------------------

scenario_dir() {
  case $1 in
    grow-*) echo "$work/grow" ;;
    *) echo "$work/$1" ;;
  esac
}

scenario_size() {
  case $1 in
    small | demo-small | grow-small) echo small ;;
    medium | demo-medium | grow-medium) echo medium ;;
    *) echo large ;;
  esac
}

is_demo() {
  case $1 in demo-* | hpc) return 0 ;; *) return 1 ;; esac
}

# applies SCENARIO STAGE: 0 runs it, 1 not for this size ("n/a"), 2 switched
# off on this platform or by the environment ("off").
applies() {
  local size
  size=$(scenario_size "$1")
  case $2 in
    tests | check) [ "$size" != small ] || return 1 ;;
    pipeline) [ "$size" = large ] || return 1 ;;
    container)
      [ "$size" = large ] || return 1
      [ "$container_on" = 1 ] || return 2
      ;;
    apptainer)
      [ "$1" = hpc ] || return 1
      [ "$apptainer_on" = 1 ] || return 2
      ;;
  esac
  return 0
}

# --- stages -------------------------------------------------------------------
# Each runs with the scenario's folder as working directory, its output going
# to the cell's log; non-zero status means FAIL.

author=(--author-given Test --author-family Author --author-email test@example.org)

stage_scaffold() { # SCENARIO DIR
  local scen=$1 dir=$2 name
  case $scen in
    grow-medium) python3 "$cli" grow "$dir" --to medium; return ;;
    grow-large) python3 "$cli" grow "$dir" --to large; return ;;
  esac
  rm -rf "$dir"
  name=e2e$(echo "$scen" | tr -d '-')
  local args=(new "$dir" --size "$(scenario_size "$scen")" --name "$name"
    --title "End-to-end check $scen" "${author[@]}")
  if is_demo "$scen"; then args+=(--demo); fi
  if [ "$scen" = hpc ]; then args+=(--addons "ci,manuscript,sharing,hpc"); fi
  python3 "$cli" "${args[@]}"
  (cd "$dir" && git_ init -q && git_ add -A && git_ commit -q -m "Scaffold compendium")
}

stage_shell() {
  in_shell "$2" 'R --version && quarto --version'
}

stage_data() {
  in_shell "$2" 'Rscript data-raw/make_synthetic.R'
  # The script must have written something to data/.
  [ -n "$(ls -A "$2/data")" ] || { echo "data/ is empty"; return 1; }
}

stage_tests() {
  in_shell "$2" "Rscript -e 'testthat::test_local()'"
}

stage_check() {
  local dir=$2 chk="$work/$1.check" log
  rm -rf "$chk"
  mkdir -p "$chk"
  # The package is built and checked outside the project, so the check
  # files never become part of the tarball. _R_CHECK_SYSTEM_CLOCK_=FALSE:
  # the clock check needs the internet.
  # shellcheck disable=SC2016 # expanded inside nix-shell
  E2E_PROJECT=$dir E2E_CHECK_DIR=$chk in_shell "$dir" \
    'cd "$E2E_CHECK_DIR" && R CMD build "$E2E_PROJECT" &&
     _R_CHECK_SYSTEM_CLOCK_=FALSE R CMD check --no-manual ./*.tar.gz' || true
  log=$(find "$chk" -path '*.Rcheck/00check.log' | head -n 1)
  [ -n "$log" ] || { echo "no 00check.log: R CMD build or check did not run"; return 1; }
  check_log "$log"
}

# check_log 00check.log: no ERROR or WARNING; every NOTE's first line (the
# "* checking ... NOTE" line) must match a pattern in the allow-list.
check_log() {
  local log=$1 bad=0 line patterns
  patterns=$(grep -v -e '^#' -e '^[[:space:]]*$' "$allowlist" || true)
  echo "--- $log"
  cat "$log"
  echo "---"
  if grep -E '\.\.\. (ERROR|WARNING)' "$log"; then bad=1; fi
  if grep -E '^Status: .*(ERROR|WARNING)' "$log"; then bad=1; fi
  while IFS= read -r line; do
    if [ -z "$patterns" ] || ! printf '%s\n' "$line" | grep -Eq -e "$patterns"; then
      echo "NOTE not in the allow-list: $line"
      bad=1
    fi
  done < <(grep -E '\.\.\. NOTE' "$log" || true)
  grep -q '^Status: ' "$log" || { echo "R CMD check did not finish"; bad=1; }
  return "$bad"
}

stage_pipeline() {
  in_shell "$2" "Rscript -e 'targets::tar_make()' -e 'p <- targets::tar_progress(); print(p); stopifnot(!any(p\$progress == \"errored\"))'"
}

stage_render() {
  local dir=$2 qmd n=0
  for qmd in "$dir"/analysis/*.qmd "$dir"/manuscript/*.qmd; do
    [ -e "$qmd" ] || continue
    n=$((n + 1))
    echo "--- $qmd"
    # From the notebook's folder: targets looks for _targets.yaml in the
    # working directory.
    # shellcheck disable=SC2016 # expanded inside nix-shell
    E2E_QMD_DIR=$(dirname "$qmd") E2E_QMD=$(basename "$qmd") in_shell "$dir" \
      'cd "$E2E_QMD_DIR" && quarto render "$E2E_QMD"'
    [ -f "${qmd%.qmd}.html" ] || { echo "no ${qmd%.qmd}.html"; return 1; }
  done
  [ "$n" -gt 0 ] || { echo "no notebooks"; return 1; }
  if is_demo "$1"; then
    # The demo's notebook prints the PERMANOVA table.
    grep -lE 'Pr\((>|&gt;)F\)' "$dir"/analysis/*.html ||
      { echo "no PERMANOVA table (Pr(>F)) in analysis/*.html"; return 1; }
  fi
}

stage_audit() {
  local dir=$2 json
  (cd "$dir" && git_ add -A && { git_ diff --cached --quiet || git_ commit -q -m "e2e"; })
  echo "tracked under data/ and data-raw/:"
  (cd "$dir" && git ls-files data data-raw)
  if (cd "$dir" && git ls-files data | grep -q .); then
    echo "a file under data/ is tracked"
    return 1
  fi
  python3 "$cli" audit "$dir" || true
  json=$(python3 "$cli" audit --json "$dir" || true)
  printf '%s' "$json" | python3 -c '
import json, sys
findings = json.load(sys.stdin)["findings"]
bad = [f for f in findings if f["severity"] in ("error", "warning")]
for f in bad:
    print("audit %s: %s" % (f["severity"], f["code"]))
sys.exit(1 if bad else 0)'
}

# R code that loads every package in DESCRIPTION (Imports and Suggests).
load_packages='d <- read.dcf("DESCRIPTION", fields = c("Imports", "Suggests"));
p <- trimws(sub("[(].*", "", unlist(strsplit(d[!is.na(d)], ","))));
p <- setdiff(p[nzchar(p)], "R");
bad <- p[!vapply(p, requireNamespace, logical(1), quietly = TRUE)];
if (length(bad)) stop("cannot load: ", paste(bad, collapse = ", "), call. = FALSE);
cat("loaded", length(p), "packages\n")'

stage_container() {
  local dir=$2 engine="" loaded ref out had_store=0 status=0
  (cd "$dir" && nix-build container.nix -o result-image)
  if command -v docker >/dev/null 2>&1; then engine=docker
  elif command -v podman >/dev/null 2>&1; then engine=podman
  else echo "neither docker nor podman found to run the image"; return 1
  fi
  loaded=$("$engine" load < "$dir/result-image")
  echo "$loaded"
  ref=$(printf '%s\n' "$loaded" | sed -n 's/^Loaded image: //p' | tail -n 1)
  [ -n "$ref" ] || { echo "could not read the image name"; return 1; }
  [ ! -f "$dir/_targets/meta/meta" ] || had_store=1
  in_image() {
    "$engine" run --rm --user "$(id -u):$(id -g)" -v "$dir:/work" "$ref" "$@"
  }
  {
    in_image Rscript -e 'cat(R.version.string, "\n")' &&
      in_image Rscript -e "$load_packages" &&
      out=$(in_image fc-match sans) && echo "fc-match sans: $out" && [ -n "$out" ] &&
      out=$(in_image) && echo "$out" &&
      # The image runs tar_make() by default; it must accept the store the
      # shell built (same builds), so there is nothing to rerun.
      { [ "$had_store" = 0 ] || printf '%s\n' "$out" | grep -q 'skipped pipeline'; }
  } || status=1
  "$engine" rmi "$ref" >/dev/null 2>&1 || true
  return "$status"
}

stage_apptainer() {
  local dir=$2 ap=()
  command -v apptainer >/dev/null 2>&1 || ap=(nix shell nixpkgs#apptainer --command)
  [ -e "$dir/result-image" ] || { echo "no result-image: run the container stage first"; return 1; }
  rm -f "$dir/e2e.sif"
  # shellcheck disable=SC2016 # expanded by the inner bash
  (cd "$dir" && ${ap[@]+"${ap[@]}"} bash -c '
    set -euo pipefail
    bash hpc/build_sif.sh result-image e2e.sif
    bash hpc/check_image.sh e2e.sif
    . hpc/apptainer.sh
    compendium_binds "$PWD"
    out=$(apptainer run --cleanenv "${COMPENDIUM_BINDS[@]}" --pwd /work e2e.sif)
    echo "$out"
    printf "%s\n" "$out" | grep -q "skipped pipeline"')
}

# --- run ----------------------------------------------------------------------

# Internal: run one stage in a child bash, where set -e works (it is ignored
# inside a function called as an if condition).
if [ -n "$run_one" ]; then
  dir=$(scenario_dir "$run_one")
  [ "$one_stage" = scaffold ] || cd "$dir"
  "stage_$one_stage" "$run_one" "$dir"
  exit 0
fi

# Results are kept in an indexed array (bash 3.2 has no associative arrays):
# cell = scenario number * 100 + stage number.
index_of() { # WORD "LIST"
  local i=0 w
  for w in $2; do
    [ "$w" != "$1" ] || { echo "$i"; return; }
    i=$((i + 1))
  done
}
result=()
failed=0
chain_failed=0
for scen in $scenarios; do
  dir=$(scenario_dir "$scen")
  si=$(index_of "$scen" "$all_scenarios")
  blocked=0
  case $scen in grow-medium | grow-large) [ "$chain_failed" = 0 ] || blocked=1 ;; esac
  for stage in $all_stages; do
    cell=$((si * 100 + $(index_of "$stage" "$all_stages")))
    if ! in_list "$stage" "$stages"; then result[cell]="-"; continue; fi
    rc=0
    applies "$scen" "$stage" || rc=$?
    if [ "$rc" = 1 ]; then result[cell]="n/a"; continue; fi
    if [ "$rc" = 2 ]; then result[cell]="off"; continue; fi
    if [ "$blocked" = 1 ]; then result[cell]="blocked"; continue; fi
    if [ "$stage" != scaffold ] && [ ! -d "$dir" ]; then
      result[cell]="FAIL"
      echo "FAIL  $scen $stage: $dir does not exist (run the scaffold stage)" >&2
      failed=1 blocked=1
      continue
    fi
    log="$logs/$scen.$stage.log"
    start=$(date +%s)
    echo ">>> $scen $stage"
    if bash "${BASH_SOURCE[0]}" --run-one "$scen" "$stage" > "$log" 2>&1; then
      result[cell]="PASS"
      echo "PASS  $scen $stage ($(($(date +%s) - start)) s)"
    else
      result[cell]="FAIL"
      failed=1 blocked=1
      echo "FAIL  $scen $stage ($(($(date +%s) - start)) s); last lines of $log:" >&2
      tail -n 40 "$log" | sed 's/^/    /' >&2
    fi
  done
  case $scen in grow-*) [ "$blocked" = 0 ] || chain_failed=1 ;; esac
done

{
  echo "research-compendium e2e on $os $(uname -m), $(date -u +%Y-%m-%dT%H:%MZ)"
  printf '%-12s' scenario
  for stage in $all_stages; do printf ' %-9s' "$stage"; done
  echo
  for scen in $scenarios; do
    si=$(index_of "$scen" "$all_scenarios")
    printf '%-12s' "$scen"
    for stage in $all_stages; do
      printf ' %-9s' "${result[si * 100 + $(index_of "$stage" "$all_stages")]}"
    done
    echo
  done
  echo "n/a: not for this size; off: not enabled here (E2E_CONTAINER, E2E_APPTAINER);"
  echo "-: not selected; blocked: an earlier stage failed"
} | tee "$work/results.txt"

exit "$failed"
