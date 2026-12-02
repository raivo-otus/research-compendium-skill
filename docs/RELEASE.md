# Release checklist

Work through this list for every release, on the branch to be released, and
tick each item in the release's pull request or notes. A release is a git tag
`vX.Y.Z` on the main branch; nothing is published anywhere else unless the
optional Zenodo step is done.

Status for 0.1.0, at the time this file was written: nothing below has been
ticked for a release yet. The local evidence so far is in
[`tests/evals/RESULTS.md`](../tests/evals/RESULTS.md).

## 1. Tests

- [ ] Unit tests pass on Python 3.9 and a current Python 3, locally:
      `python3 -m unittest discover -s tests/unit -t .`
- [ ] End to end passes on x86_64 Linux: `bash tests/e2e/run.sh`, every cell
      PASS (or `n/a`), results table copied into `tests/evals/RESULTS.md`.
- [ ] CI is green on GitHub for the release commit: `unit` (Linux and macOS,
      Python 3.9 and 3.12), `leak`, `e2e-linux`, `e2e-macos`.
      **CI is the only test of record for two things**, which no local run has
      covered so far:
      - the Apptainer stage (`e2e-linux` with `E2E_APPTAINER=1`:
        `hpc/check_image.sh` and the pipeline under `apptainer run
        --cleanenv`), because the local test host blocks unprivileged user
        namespaces;
      - macOS end to end (`e2e-macos`: shell, data, tests, check, pipeline,
        render, audit on aarch64-darwin) and the hpc script tests under macOS's
        bash 3.2 and openrsync.
      Do not tag before these have passed at least once on GitHub.
- [ ] Manual macOS image build, recorded: on an Apple Silicon Mac with a Linux
      builder that can build x86_64-linux (see
      `research-compendium/references/container-and-hpc.md`), scaffold a large
      demo, `nix-build container.nix -o result-image`, load it and run the
      smoke test. Record the date, macOS and Nix versions, the builder used and
      the result in `tests/evals/RESULTS.md`, and update the "not tested" notes
      in `container-and-hpc.md` and `SKILL.md` accordingly.
- [ ] If `SKILL.md` or the references changed what the agent is told, the evals
      in `tests/evals/` were rerun and `RESULTS.md` updated.
- [ ] `shellcheck` is clean on `install.sh`, `tests/e2e/run.sh`,
      `tools/install-hooks.sh` and the templates' shell scripts.

## 2. Privacy

- [ ] `python3 tools/leak_check.py --tree` and `python3 tools/leak_check.py
      --history` both exit 0 **with the local denylist** (`.leak-denylist` at
      the repository root, gitignored; the tool picks it up automatically).
      CI runs only the generic rules (`--no-denylist`), so this local run is the
      one that checks names.
- [ ] The commit author e-mail of every commit in the release is one the
      maintainer has confirmed for public use (for example a GitHub noreply
      address): `git log --format='%an %ae' | sort -u`. Ask before tagging.

## 3. Content

- [ ] Harness install paths in `README.md` re-verified against each harness's
      current documentation, and the check date in the README updated. Drop a
      harness whose documentation cannot be reached or no longer matches.
- [ ] Tested versions at the end of `SKILL.md` match the pin and the versions
      the end-to-end run used.
- [ ] The CSC site profile still matches CSC's public documentation, if the
      release touched it.

## 4. Version and tag

- [ ] Version bumped and dated in `CHANGELOG.md` (replace "unreleased" with the
      date) and in `CITATION.cff` (`version`, and add `date-released:
      YYYY-MM-DD`). Add `repository-code:` to `CITATION.cff` once the public
      URL is known.
- [ ] Release commit merged to main; annotated tag on it:
      `git tag -a vX.Y.Z -m "research-compendium-skill X.Y.Z"`, then push the
      tag (the maintainer's decision).
- [ ] Optional: a GitHub release from the tag, with the CHANGELOG section as
      its notes.

## 5. Archive (optional)

- [ ] Zenodo: enable the repository in Zenodo's GitHub integration before
      making the GitHub release, so the release is archived with a DOI. Check
      the Zenodo record's metadata (it reads `CITATION.cff`), then add the
      concept DOI to `README.md` ("How to cite") and to `CITATION.cff`
      (`doi:` or `identifiers:`) in a follow-up commit.
