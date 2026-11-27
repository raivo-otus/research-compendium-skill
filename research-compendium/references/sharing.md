# Sharing, archiving and citing

The paper's last step is to share the compendium so others can find, cite and
rerun it. Code, data and text are shared differently, and each gets its own
licence.

## Licences

| What | Licence | Where it is set |
|---|---|---|
| Code | An OSI licence; the template uses MIT | `LICENSE` (R's two-line stub: year and holder), `LICENSE.md` (full text), DESCRIPTION `License: MIT + file LICENSE`, `CITATION.cff` `license`, `.zenodo.json` `license` |
| Data, where it may be shared | CC0 or CC-BY, in its own deposit | The data repository's record; the README's Data section points to it |
| Text and figures | CC-BY 4.0 | The README's Licence section (the template states this by default) |

The licence is the user's choice; the template's defaults are suggestions. To
change the code licence, change all five places listed in the table (the
Zenodo identifier is lower case, for example `mit`). The copyright holder in
`LICENSE` comes from the author given to `new`; check it is the right person
or institution.

Data that may not be shared (personal, licensed, under a data use agreement)
is never shared through the compendium. The README says who may access it and
how to request access; the synthetic data lets others run the code anyway.

## Version control and releases

- The compendium lives in git. Before sharing, run `compendium.py audit` and
  resolve every data finding (`DATA_TRACKED`, `DATA_IN_HISTORY`,
  `GITIGNORE_DATA`, `SITE_ENV_TRACKED`): once a repository is public, data in
  its history is disclosed.
- Rendered outputs, the targets store and Quarto's `_freeze/` are not
  committed. Output is disposable, and rendered output can contain
  individual-level data. Results are shared through the manuscript, or as
  release assets chosen on purpose.
- A release is a git tag (for example `v1.0.0`) on the commit the paper used.

## Citation metadata: the sharing add-on

```sh
python3 <skill-dir>/scripts/compendium.py add PATH sharing
```

It adds:

- `CITATION.cff` (Citation File Format 1.2.0). GitHub shows a "Cite this
  repository" button from it.
- `.zenodo.json`, the metadata Zenodo uses when it archives a GitHub release.
  Zenodo prefers it over `CITATION.cff` when both exist, so keep the two in
  step.

The title comes from DESCRIPTION. **The authors, ORCID iDs and affiliations
are `EDIT-ME` values that the user fills in**, because the tool cannot know
them; they are invalid on purpose, so a validator (and GitHub's button) reports
any that are left. List the authors in citation order; remove the `orcid` entry
of an author without one. The agent asks the user for these values and never
invents them.

## Archiving with a DOI

The usual route is Zenodo's GitHub integration:

1. The user connects the repository to Zenodo (once, in Zenodo's GitHub
   settings).
2. Make a GitHub release from the tag. Zenodo archives it and mints a DOI.
3. Add the DOI to `CITATION.cff` (`doi:`, together with `version` and
   `date-released`) and to the Citation section of README.md, and commit.

Other DOI-issuing repositories (OSF, Figshare, a university repository) work
too: archive a tagged release as a file.

## Archiving the environment (large)

The strongest long-term record of the environment is the built image. Attach
`result-image` (the compressed docker archive from `nix-build container.nix -o
result-image`; the link points to a `.tar.gz`) to the release, or archive it
next to the code. It holds software only, never data, so it can be shared
under the software's licences. It is large (about 3.4 GB of content), so check
the repository's size limits.

`default.nix` with its pin is the compact record: anyone with Nix can rebuild
the same environment as long as nixpkgs and its binary cache stay reachable.

## A compendium is not a CRAN package

A compendium uses the R package layout but is not submitted to CRAN or
Bioconductor: its purpose is to reproduce one analysis, and it carries files
(notebooks, data scripts, Nix files) that a package would not. Share it as a
repository and an archived release, and cite it next to the paper.

## Checklist before sharing

- [ ] `audit` shows no errors, except a `PKG_MISSING_IN_NIX` for a package
      deliberately added for one platform only (see [auditing](auditing.md));
      data findings resolved and history clean.
- [ ] README: About, Data (source and access), Running and Citation are filled
      in; the README comments are replaced.
- [ ] `data-raw/README.md` lists every raw input with source, access terms and
      checksum.
- [ ] Licences chosen and consistent in every file.
- [ ] `CITATION.cff` and `.zenodo.json` have no `EDIT-ME` left
      (`grep -n EDIT-ME CITATION.cff .zenodo.json`).
- [ ] CI is green, if the `ci` add-on is used.
- [ ] Tag, release, DOI; DOI added to `CITATION.cff` and README.
- [ ] Large: the image archived with the release (optional).
