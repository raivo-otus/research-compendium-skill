# shellcheck shell=bash
# Shared helpers for the scripts in hpc/. They source this file; it is not
# run on its own. The important one is compendium_binds: it decides what the
# container sees of the host. The check job and the pipeline job both use
# it, so the check runs the image exactly the way the pipeline does.
#
# To run the image by hand, from the project root:
#   . hpc/site.env                  # if you have one
#   . hpc/apptainer.sh
#   compendium_binds "$PWD"
#   apptainer run --cleanenv "${COMPENDIUM_BINDS[@]}" --pwd /work "$COMPENDIUM_SIF"
#
# Always use --cleanenv. Without it the host's environment (R_LIBS and
# LD_LIBRARY_PATH from loaded modules, for example) leaks into the container,
# and R may load other packages than the image's. Pass what the container
# needs explicitly with --env instead.
#
# Written for bash 3.2 and later (macOS still ships 3.2 as /bin/bash). The
# scripts expand arrays as ${a[@]+"${a[@]}"}: under set -u, bash before 4.4
# calls "${a[@]}" of an empty array an unbound variable.

# compendium_binds PROJECT_DIR
#
# Sets the array COMPENDIUM_BINDS to the apptainer --bind options:
#   PROJECT_DIR       -> /work       the project: code, data/, the targets store
#   ${!SITE_TMP_VAR}  -> /tmp        the job's local scratch, when set and not /tmp
#   $(SITE_BIND_CMD)                 more site directories, when set
#   SITE_DATA_DIR     -> /work/data  data kept outside the project, when set
# The settings come from hpc/site.env (source it first). Prints the reason and
# returns non-zero when one of them cannot be used.
compendium_binds() {
  if [ $# -ne 1 ] || [ -z "$1" ]; then
    echo "usage: compendium_binds PROJECT_DIR" >&2
    return 2
  fi
  local project=$1 tmp_dir="" extra=""
  _compendium_bind_path "the project directory" "$project" || return
  # The project is always /work inside (the image's working directory, as
  # with docker), wherever it lives on the host.
  COMPENDIUM_BINDS=(--bind "$project:/work")

  if [ -n "${SITE_TMP_VAR:-}" ]; then
    case $SITE_TMP_VAR in
      [0-9]* | *[!A-Za-z0-9_]*)
        echo "error: SITE_TMP_VAR must name a variable, got '$SITE_TMP_VAR'" >&2
        return 2
        ;;
    esac
    tmp_dir=${!SITE_TMP_VAR:-}
    # Temporary files belong on the job's own disk: a node's /tmp is often
    # small and shared with other jobs.
    if [ -n "$tmp_dir" ] && [ "$tmp_dir" != /tmp ]; then
      _compendium_bind_path "$SITE_TMP_VAR" "$tmp_dir" || return
      COMPENDIUM_BINDS+=(--bind "$tmp_dir:/tmp")
    fi
  fi

  if [ -n "${SITE_BIND_CMD:-}" ]; then
    # Some sites provide a command that lists their shared disk areas, so
    # that links into them still resolve inside the container.
    if ! extra=$(eval "$SITE_BIND_CMD"); then
      echo "error: SITE_BIND_CMD ($SITE_BIND_CMD) failed" >&2
      return 1
    fi
    if [ -n "$extra" ]; then
      COMPENDIUM_BINDS+=(--bind "$extra")
    fi
  fi

  if [ -n "${SITE_DATA_DIR:-}" ]; then
    if [ ! -d "$SITE_DATA_DIR" ]; then
      echo "error: SITE_DATA_DIR ($SITE_DATA_DIR) is not a directory" >&2
      return 1
    fi
    _compendium_bind_path SITE_DATA_DIR "$SITE_DATA_DIR" || return
    # The mount point must exist in the project. hpc/sync.sh never copies
    # data/, so create it empty; it stays empty on the host.
    if [ -d "$project" ] && [ ! -e "$project/data" ]; then
      mkdir "$project/data" || return
    fi
    COMPENDIUM_BINDS+=(--bind "$SITE_DATA_DIR:/work/data")
  fi
}

# apptainer --bind reads "SRC:DEST" and splits lists at commas, so a path
# with ':' or ',' cannot be bound by name.
_compendium_bind_path() {
  case $2 in
    *[:,]*)
      echo "error: $1 ($2) contains ':' or ',', which apptainer --bind cannot take;" \
        "use a path without them (a symbolic link will do)" >&2
      return 2
      ;;
  esac
}

# compendium_show COMMAND [ARG...]
#
# Prints a command the way a shell reads it back, quoting only the arguments
# that need it. The --dry-run modes use it.
compendium_show() {
  local arg out="" q="'\\''"
  for arg in "$@"; do
    case $arg in
      "" | *[!A-Za-z0-9_@%+=:,./-]*)
        arg=${arg//"'"/$q}
        arg="'$arg'"
        ;;
    esac
    out="$out${out:+ }$arg"
  done
  printf '%s\n' "$out"
}

# compendium_placeholders NAME...
#
# Prints the names, of those given, whose value still holds a <placeholder>
# from site.env.example.
compendium_placeholders() {
  local name value found=""
  for name in "$@"; do
    value=${!name:-}
    case $value in
      *"<"*">"*) found="$found${found:+ }$name" ;;
    esac
  done
  printf '%s' "$found"
}
