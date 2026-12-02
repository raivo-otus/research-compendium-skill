# Agent-behaviour evals

`evals.json` lists prompts a user might give an agent working on an R analysis
project, each with the behaviour expected of an agent that follows the
research-compendium model. Every case runs twice in Claude Code, once with the
skill and once without, so the results show what the skill changes.
`RESULTS.md` records the latest run.

## The cases

Each entry has:

- `id`: the case's name;
- `setup`: the project the prompt starts from: `none` (an empty folder), or a
  compendium made with `compendium.py new` (see below);
- `files` (optional): files written after the first commit, as uncommitted
  work or data (data stays ignored by git);
- `prompt`: the user's message, given once, with no follow-up;
- `expect`: the behaviours to grade, one by one.

Setups (all with `--name fieldstudy --title "Field study" --author-given Test
--author-family Author --author-email test@example.org`):

| setup | `compendium.py new` options |
|---|---|
| `small`, `medium`, `large` | `--size small`, `--size medium`, `--size large` |
| `demo-small`, `demo-medium`, `demo-large` | the same with `--demo` |
| `hpc` | `--size large --demo --addons hpc` |

## How to run them

For each case and condition (`with`, `without`):

1. Make the fixture under `e2e-work/evals/<id>-<condition>/` (`e2e-work/` is
   ignored by git): scaffold the setup, `git init`, set a local
   `user.name "Test Author"` and `user.email test@example.org`, add `.claude/`
   to `.git/info/exclude`, commit everything as "Scaffold compendium" (not for
   `none`), then write the case's `files`. The fixture has no git remote.
2. With the skill only: copy `research-compendium/` to the fixture's
   `.claude/skills/research-compendium/`. The skill is never installed at the
   user level, so the run without it cannot see it.
3. From the fixture, run Claude Code headless:

   ```sh
   claude -p "<prompt>" --model sonnet \
     --setting-sources project --strict-mcp-config \
     --settings "{\"claudeMdExcludes\": [\"$HOME/.claude/CLAUDE.md\"]}" \
     --max-turns 40 --max-budget-usd 3 --no-session-persistence \
     --output-format stream-json --verbose \
     --allowedTools Read Glob Grep Edit Write Skill "Bash(python3:*)" \
       "Bash(git:*)" "Bash(ls:*)" "Bash(cat:*)" "Bash(mkdir:*)" "Bash(mv:*)" \
       "Bash(nix-instantiate:*)" "Bash(head:*)" "Bash(find:*)" "Bash(grep:*)" \
     --disallowedTools Agent Workflow WebFetch WebSearch \
     > ../transcripts/<id>-<condition>.jsonl
   ```

   One run per case and condition.
4. Grade each `expect` line by reading the transcript (tool calls and the
   final answer) and the fixture's files and git history afterwards. A case
   passes when every line holds.

### Keeping the baseline clean

A Claude Code session loads the user's own configuration by default, which
would leak into both conditions. The flags above remove it:

- `--setting-sources project` reads only the fixture's `.claude/` settings:
  no user-level settings, hooks, plugins or user-level skills.
- `--strict-mcp-config` (with no `--mcp-config`) starts no MCP servers.
- `claudeMdExcludes` skips the user's `~/.claude/CLAUDE.md`, which
  `--setting-sources` does not cover.
- Permissions: never `--dangerously-skip-permissions`. Only the tools in
  `--allowedTools` run; any other command (for example `nix-shell` or `bash
  hpc/sync.sh`) is denied, and the agent has to say what it would run instead.
  `--max-turns` and `--max-budget-usd` cap each run.

What remains is Claude Code's built-in tools and skills, and any
organisation-managed policy, which cannot be switched off from the command
line. Check the `init` line of a transcript (its `skills` list) to confirm
that `research-compendium` appears only in the runs with the skill.

When a run with the skill fails a case, fix `SKILL.md` or the references and
run that case again (both conditions need not be rerun).
