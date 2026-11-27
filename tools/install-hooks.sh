#!/usr/bin/env bash
# Install the pre-commit leak guard into this clone.
set -euo pipefail
root="$(git rev-parse --show-toplevel)"
hook="$root/.git/hooks/pre-commit"
mkdir -p "$(dirname "$hook")"
cat > "$hook" <<'HOOK'
#!/usr/bin/env bash
# Abort the commit when the leak guard finds personal details in staged changes.
root="$(git rev-parse --show-toplevel)"
cd "$root" && python3 tools/leak_check.py --staged || {
  echo "leak_check: commit aborted (see hits above)" >&2
  exit 1
}
HOOK
chmod +x "$hook"
echo "installed $hook"
