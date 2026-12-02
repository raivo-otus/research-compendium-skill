# research-compendium-skill

An [Agent Skill](#install) that teaches an AI coding agent to set up, work in,
grow, audit and share **R research compendia**: analysis projects shaped like
an R package, with a pinned Nix environment, data kept out of git, Quarto
notebooks and, when the computation calls for it, a {targets} pipeline and a
container image for HPC.

It is for researchers who analyse data in R and want the project to be
rerunnable by someone else (a colleague, a reviewer, themselves in two years),
and for teams who want every project laid out the same way. The agent does the
scaffolding and the bookkeeping; the skill tells it where things go and which
shortcuts not to take.

The skill is the folder [`research-compendium/`](research-compendium/): a
`SKILL.md`, topic references, templates and a Python script. It needs no
Claude-only features and works in any harness that loads Agent Skills.

- [The paper and its principles](#the-paper-and-its-principles)
- [Two added layers: Nix and targets](#two-added-layers-nix-and-targets)
- [Three sizes](#three-sizes)
- [Install](#install)
- [Example prompts](#example-prompts)
- [The script](#the-script)
- [Requirements](#requirements)
- [What has been tested](#what-has-been-tested)
- [FAQ](#faq)
- [Prior art](#prior-art)
- [Contributing](#contributing)
- [Licence](#licence) and [how to cite](#how-to-cite)

## The paper and its principles

The skill builds on:

> Marwick, B., Boettiger, C. & Mullen, L. (2018). Packaging Data Analytical
> Work Reproducibly Using R (and Friends). *The American Statistician* 72(1),
> 80–88. doi:[10.1080/00031305.2017.1375986](https://doi.org/10.1080/00031305.2017.1375986)

Its three principles, paraphrased:

1. Organise files by the prevailing conventions of the community: for R, the
   R package layout.
2. Keep data, method and output clearly separate, while expressing how they
   relate. Data is read-only; output is disposable and can be regenerated.
3. Specify the computational environment that was used.

How each principle becomes a rule in the skill, and what the skill changes
from the paper's own recommendations:
[`references/principles.md`](research-compendium/references/principles.md).

## Two added layers: Nix and targets

| The paper used | This skill uses | Why |
|---|---|---|
| Docker, with packrat or checkpoint for R packages | One pinned `default.nix` (plain Nix, no flakes) | The same package set gives the development shell, CI and the container image, so they cannot drift. A nixpkgs commit pins system libraries and tools as well as R packages. |
| Make (or remake, drake) | {targets}, at the large size only | targets is drake's successor: it skips steps whose inputs did not change and runs branches in parallel. Small and medium projects do not pay its overhead. |

Python and system tools enter through the same Nix environment, not as a
second package manager.

## Three sizes

Pick the smallest size that fits; grow when a signal for the next one appears.
The size is recorded in `DESCRIPTION` as `Config/compendium/size`.

| Size | Choose it when |
|---|---|
| small | The data arrives analysis-ready (or one script makes it so) and notebooks compute directly from it |
| medium | The same code appears in two or more notebooks, or a function needs a test |
| large | Steps are slow enough that rerunning them hurts; many model fits or branches; several notebooks need the same expensive result; HPC is needed |

The trees below are what `compendium.py new` writes (skeletons: one
placeholder per slot, no domain code). `data/` is empty and ignored by git.

<table>
<tr><th>small</th><th>medium</th><th>large</th></tr>
<tr><td valign="top">

```
├── analysis
│   └── explore.qmd
├── data
├── data-raw
│   ├── make_data.R
│   ├── make_synthetic.R
│   └── README.md
├── default.nix
├── DESCRIPTION
├── .envrc
├── .gitignore
├── LICENSE
├── LICENSE.md
├── .Rbuildignore
├── README.md
└── shell.nix
```

</td><td valign="top">

```
├── analysis
│   ├── explore.qmd
│   └── summary.qmd
├── data
├── data-raw
│   ├── make_data.R
│   ├── make_synthetic.R
│   └── README.md
├── man
│   └── object_summary.Rd
├── R
│   └── object_summary.R
├── tests
│   ├── testthat
│   │   └── test-object_summary.R
│   └── testthat.R
├── default.nix
├── DESCRIPTION
├── .envrc
├── .gitignore
├── LICENSE
├── LICENSE.md
├── NAMESPACE
├── .Rbuildignore
├── README.md
└── shell.nix
```

</td><td valign="top">

```
├── analysis
│   ├── explore.qmd
│   ├── results.qmd
│   ├── summary.qmd
│   └── _targets.yaml
├── data
├── data-raw
│   ├── make_data.R
│   ├── make_synthetic.R
│   └── README.md
├── man
│   └── object_summary.Rd
├── R
│   └── object_summary.R
├── tests
│   ├── testthat
│   │   └── test-object_summary.R
│   └── testthat.R
├── container.nix
├── default.nix
├── DESCRIPTION
├── .envrc
├── .gitignore
├── LICENSE
├── LICENSE.md
├── NAMESPACE
├── .Rbuildignore
├── README.md
├── shell.nix
├── _targets.R
└── _targets.yaml
```

</td></tr>
</table>

Add-ons, at creation (`--addons`) or later (`add`):

| Add-on | Adds | Sizes |
|---|---|---|
| `ci` | `.github/workflows/check.yml`: builds the shell, makes the synthetic data, runs tests, pipeline and notebooks | any |
| `manuscript` | `manuscript/` (Quarto paper, `references.bib`) | any |
| `sharing` | `CITATION.cff`, `.zenodo.json` | any |
| `hpc` | `hpc/`: build the `.sif`, a shared Apptainer bind helper, SLURM check and pipeline jobs, a submit wrapper, rsync scripts, a site profile (`generic-slurm` or `csc`) | large only |

`--demo` fills any size with a worked example (vegan on seeded synthetic
community counts: Bray–Curtis distances, Shannon diversity, a PERMANOVA). The
same demo at each size shows the upgrade path.

Details per file: [`references/sizes-and-layout.md`](research-compendium/references/sizes-and-layout.md).

## Install

Clone this repository, then copy the skill into the folder your harness reads
skills from. `install.sh` does the copy and records a fingerprint:

```sh
git clone https://github.com/raivo-otus/research-compendium-skill.git
cd research-compendium-skill
bash install.sh                 # Claude Code, user level: ~/.claude/skills
bash install.sh DEST            # any other skills folder
```

It installs to `DEST/research-compendium` and writes
`DEST/.research-compendium-deploy`. Run it again after `git pull` to update.
If you edited the installed copy since, it lists the changed files and stops;
`--force` replaces them. Copying `research-compendium/` by hand works too.

Skills folders, checked against each harness's documentation on 2026-12-02:

| Harness | User level (all projects) | Project level (commit it to share with a team) | Docs |
|---|---|---|---|
| Claude Code | `~/.claude/skills/` | `.claude/skills/` | [Skills](https://code.claude.com/docs/en/skills) |
| OpenAI Codex (CLI, IDE extension) | `~/.agents/skills/` | `.agents/skills/` (in the working folder or a parent, up to the repository root) | [Build skills](https://learn.chatgpt.com/docs/build-skills) |
| Gemini CLI | `~/.gemini/skills/` or `~/.agents/skills/` | `.gemini/skills/` or `.agents/skills/` | [Agent Skills](https://geminicli.com/docs/cli/skills/) |
| GitHub Copilot (CLI, cloud agent, agent mode in VS Code, Visual Studio, JetBrains) | `~/.copilot/skills/` or `~/.agents/skills/` | `.github/skills/`, `.claude/skills/` or `.agents/skills/` | [About agent skills](https://docs.github.com/en/copilot/concepts/agents/about-agent-skills) |

So, for example, `bash install.sh ~/.agents/skills` serves Codex, Gemini CLI
and Copilot at once, and `bash install.sh path/to/project/.claude/skills`
installs for one project. Other harnesses that read the Agent Skills format
should work too; check where they look for skills.

The agent loads the skill when a request matches its description (starting a
reproducible R analysis, a research compendium, adding a package to a Nix
analysis environment, targets, the container, SLURM/Apptainer, sharing an
analysis) or when the working folder looks like a compendium. It stays out of
ordinary CRAN or Bioconductor package development.

## Example prompts

- "Start a new analysis project here. I have a 50 MB preprocessed `.rds`
  object; I'll explore it in a couple of Quarto notebooks and make figures for
  a paper." (Small, no targets.)
- "Show me how a medium compendium works, with the demo."
- "Add the data.table package; I want it in `analysis/explore.qmd`."
  (DESCRIPTION and `default.nix`, never `install.packages()`.)
- "One chunk in `explore.qmd` now takes two hours and three notebooks need its
  result. What should I do?" (Propose growing to large.)
- "I need Shannon diversity per sample in two notebooks. Where should that go?"
- "Audit this project and tell me what to fix first."
- "Build the container image." / "Set this up for our SLURM cluster."
- "Commit my work." (Data stays out of git.)
- "The paper is accepted. How do I share this so others can rerun and cite it?"

These are close to the cases in [`tests/evals/`](tests/evals/), which records
how an agent behaves with and without the skill.

## The script

`research-compendium/scripts/compendium.py` (Python 3.9+, standard library
only) runs before any R environment exists. The agent calls it; you can too.

| Command | Does |
|---|---|
| `new PATH --size small\|medium\|large --name PKG --title ... --author-given ... --author-family ... [--author-email ...] [--addons ci,manuscript,sharing,hpc] [--profile generic-slurm\|csc] [--demo]` | Scaffolds a compendium. Asks nothing: every value is passed. |
| `grow PATH --to medium\|large` | Adds the next size's files and packages, then prints the manual steps (move code into `R/`, heavy steps into `_targets.R`, notebooks onto the store). |
| `add PATH ci\|manuscript\|sharing\|hpc [--profile ...]` | Adds an add-on later. `hpc` refuses unless the compendium is large. |
| `adopt PATH --size ...` | Records the size of an existing project in its DESCRIPTION, and nothing else. |
| `audit PATH [--json]` | Read-only checks against the model, each with a fix hint: size vs files, data tracked by git (now or in history), `.gitignore`, DESCRIPTION vs `default.nix` packages, `shell.nix`/`container.nix` wiring, the targets store, renv or flake traces. Exit 1 on any error. |

`new`, `grow` and `add` never overwrite an existing file. Exit status 2 means a
usage error or a refusal, and then nothing was written. Every audit finding
and its fix: [`references/auditing.md`](research-compendium/references/auditing.md).

## Requirements

- **Nix**, any install (`nix-shell`; flakes not needed). direnv with `use nix`
  is optional.
- **Python 3.9 or later** for the script, standard library only.
- **git**.
- For the container image (large): x86_64 Linux, or a Linux builder on macOS
  (the options are in
  [`references/container-and-hpc.md`](research-compendium/references/container-and-hpc.md));
  Docker or Podman to try it locally.
- For HPC (`hpc` add-on): Apptainer and SLURM on the cluster, rsync on both
  ends.

R, Quarto and every R package come from the compendium's Nix environment; do
not install them separately. Linux (x86_64) and macOS (Apple Silicon) are the
supported platforms; see the next section for what has run where.

## What has been tested

- **Unit tests** (`tests/unit/`) for the script, the installer and the leak
  guard, on Python 3.9 and current Python 3.
- **End to end** (`tests/e2e/run.sh`): every size, the demos, a compendium
  grown small → medium → large, and a large demo with every add-on, each built
  and run for real in its own Nix shell: tests, `R CMD check` (no NOTEs),
  pipeline, notebooks, audit, the container image. All passed on x86_64 Linux
  on 2026-12-02 ([results](tests/evals/RESULTS.md#end-to-end-run-local)).
- **Agent evals** (`tests/evals/`): 8 prompts, graded by hand, with and
  without the skill: 8/8 with it, 4/8 without
  ([results](tests/evals/RESULTS.md)).
- **Not yet run**: the repository's CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml))
  has not run on GitHub. It is the test of record for macOS (the environments
  were evaluated there but not built) and for the Apptainer stage. Building
  the image on a Mac through a Linux builder has not been tried.

Tested versions are listed at the end of
[`SKILL.md`](research-compendium/SKILL.md#tested-versions).

## FAQ

**Why not renv?** renv pins R packages but not R, system libraries or
command-line tools, and its packages are installed per machine, so the
container needs a second recipe. One pinned `default.nix` covers all of it and
gives the shell, CI and the image from one package list. Mixing renv,
`install.packages()` or conda into a Nix compendium makes two package lists
that drift, so the skill never does it. The audit flags renv traces and points
to a migration.

**Why not flakes?** Flakes need an experimental feature switched on, which many
Nix installs (including machines next to clusters) do not have, and they add
learning load. A plain `default.nix` pinned to a nixpkgs commit works with
`nix-shell` and direnv everywhere. The audit recognises a flake-only project
and suggests how to move it.

**Why not always use targets?** Most analyses do not need it. When the data
arrives preprocessed and notebooks run in minutes, a pipeline adds files,
concepts and a store to maintain for no gain. Size discipline is the point:
targets comes in at the large size, when steps are slow or shared, and `grow`
moves a project there when it is needed.

**Why is data never in git?** Data can be large, licensed, or about people, and
git keeps every version forever: a file committed once by mistake stays in the
history of every clone. Data is shared through its own deposit under its own
access rules. The compendium commits the scripts that build the analysis-ready
data, `MANIFEST` checksum files, and a seeded script that makes a synthetic
stand-in, so the code still runs (and CI tests it) without the real data. Data
never goes into the container image either, and the sync scripts leave it
behind unless told otherwise.

**Was HPC really tested?** Up to the Apptainer step, which is the common floor
across very different clusters. Locally, `hpc/build_sif.sh` converted the image
to a `.sif`. Running it needs unprivileged user namespaces, which the test host
blocks (see Troubleshooting in
[`references/container-and-hpc.md`](research-compendium/references/container-and-hpc.md)),
so `check_image.sh` and the pipeline under `apptainer run --cleanenv` are left
to the repository's CI job, which has not run yet. The SLURM scripts are
shellcheck-clean and tested in dry-run mode only; no real SLURM queue was used.
The sync script was tested with real rsync between local folders.

**Does it work without Claude?** Yes. The skill is plain Markdown, templates and
a stdlib Python script. Any agent that loads Agent Skills, or reads
`SKILL.md` when told to, can follow it.

## Prior art

The paper itself grew alongside [rrtools](https://github.com/benmarwick/rrtools),
which bootstraps a compendium as an R package using devtools and usethis. The
paper also discusses ProjectTemplate, makeProject, prodigenr and workflowr
(project templates and workflows), Gandrud's project structure, Project TIER,
several researchers' personal compendium templates, and rOpenSci's
Reproducibility Guide.

This skill keeps rrtools' idea (a compendium is an R package) and differs in
three ways: Nix instead of Docker plus a package snapshot; {targets} only at the
large size; and it is written for an agent, with an audit that brings existing
projects under the model. [rix](https://docs.ropensci.org/rix/) generates Nix
environments for R; the skill uses a hand-written `default.nix` instead,
because the container must reuse the same package set, but rix can still help
pick a nixpkgs pin.

## Contributing

Issues and pull requests are welcome. Before sending a change:

```sh
python3 -m unittest discover -s tests/unit -t .     # must also pass on Python 3.9
bash tests/e2e/run.sh                                # needs Nix; slow; see the script's header
bash tools/install-hooks.sh                          # once: the pre-commit leak guard
```

- The skill's Python is standard library only and runs on Python 3.9.
- Shell scripts are shellcheck-clean and run under macOS's bash 3.2.
- **No personal details.** `tools/leak_check.py` blocks e-mail addresses, home
  paths, cluster project numbers and tokens (CI runs it on the tree and the
  history). The pre-commit hook adds a local denylist, `.leak-denylist` at the
  repository root, which is gitignored: put your own names, usernames and
  project names there.
- Keep `SKILL.md` short; detail belongs in `references/`. After changing what
  the agent is told, rerun the evals in [`tests/evals/`](tests/evals/README.md).
- Release steps: [`docs/RELEASE.md`](docs/RELEASE.md). Changes:
  [`CHANGELOG.md`](CHANGELOG.md).

## Licence

MIT, for the whole repository: see [LICENSE](LICENSE). Compendia made with the
skill start with an MIT licence for their code, held by the author named at
scaffold time; data and text are licensed separately
([`references/sharing.md`](research-compendium/references/sharing.md)).

## How to cite

Cite the skill with the metadata in [`CITATION.cff`](CITATION.cff) (GitHub's
"Cite this repository" reads it):

> raivo-otus (2026). *research-compendium-skill* (version 0.1.0). An Agent
> Skill for R research compendia with Nix and targets.

and please also cite the paper it builds on (Marwick, Boettiger & Mullen 2018,
above).
