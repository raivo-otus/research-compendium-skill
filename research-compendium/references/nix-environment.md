# The Nix environment

Every compendium gets its software (R, the R packages, Quarto and any other
tool) from one pinned `default.nix`. The shell, CI and the container image are
all built from it, so they have the same versions. Plain Nix: `nix-shell` and
direnv's `use nix` work on any Nix install; flakes are not needed.

## The rules

- Change the environment only by editing DESCRIPTION **and** `default.nix`,
  then leave and re-enter the shell. The two package lists must agree; the
  audit checks that they do.
- Never `install.packages()`, renv, pak, `remotes::install_*`,
  `BiocManager::install()`, `devtools::install*()`, `pip install` or conda in a
  compendium. A package installed that way exists on one machine only, and
  nothing pins its version. In the shell such installs fail anyway: the
  library is in the read-only Nix store and the personal library is switched
  off.
- Run R, Rscript and Quarto inside the shell, from the project root.
- Moving the pin is a deliberate change with a recorded date and reason.

## Entering the shell

```sh
nix-shell                                   # interactive shell
nix-shell --run "Rscript -e 'testthat::test_local()'"   # one command
direnv allow                                # once; then cd loads the shell
```

The first `nix-shell` downloads R, the packages and Quarto from the NixOS
binary cache (about 1.1 GiB for a small compendium, 3 GiB unpacked) and builds
what is not cached (with this pin: the patched Quarto, see below). Later runs
start in seconds. `nix-shell` creates no GC root, so `nix-collect-garbage` can
remove the environment, which is then downloaded again.

To check that R sees only Nix packages:

```sh
nix-shell --run "Rscript -e 'stopifnot(all(startsWith(normalizePath(.libPaths()), \"/nix/store\")))'"
```

## Anatomy of default.nix

```nix
{ system ? builtins.currentSystem }:     # a function of system: also evaluable for another platform
let
  pkgs = import (fetchTarball {
    url = "https://github.com/NixOS/nixpkgs/archive/<rev>.tar.gz";   # the pin: one commit
    sha256 = "<hash>";                    # fetchTarball refuses a download with another hash
  }) {
    inherit system;
    config = { };                         # the user's nixpkgs config can never change this environment
    overlays = [ quartoPandocFix ];       # fixes applied to the package set itself
  };
  quartoPandocFix = final: prev: { ... }; # see "Patches" below
  rpkgs = builtins.attrValues {
    inherit (pkgs.rPackages)
      # compendium:rpkgs-begin
      here
      knitr
      rmarkdown
      # compendium:rpkgs-end
      ;
  };
  devOnly = builtins.attrValues { inherit (pkgs.rPackages) languageserver roxygen2; };
  system_packages = [ pkgs.R pkgs.quarto ];
  shell = pkgs.mkShell {
    buildInputs = rpkgs ++ devOnly ++ system_packages;
    LANG = "en_US.UTF-8";
    LC_ALL = "en_US.UTF-8";
    R_LIBS_USER = "/dev/null/disabled-user-library";
    LOCALE_ARCHIVE = pkgs.lib.optionalString pkgs.stdenv.isLinux
      "${pkgs.glibcLocales}/lib/locale/locale-archive";
  };
in
{ inherit pkgs rpkgs devOnly system_packages shell; }
```

| Part | Why |
|---|---|
| Function of `system` | `container.nix` evaluates it for `x86_64-linux` on any machine, and you can check another platform from yours (`--argstr system aarch64-darwin`). |
| `fetchTarball` with `sha256` | The commit fixes every version; the hash makes the download tamper-evident. |
| `config = { }` | Without it, `~/.config/nixpkgs/config.nix` or `NIXPKGS_CONFIG` (allowBroken, packageOverrides, ...) would change the environment on one machine. Environment variables such as `NIXPKGS_ALLOW_BROKEN=1` and `NIXPKGS_ALLOW_UNFREE=1` still act; do not set them for a compendium. |
| `rpkgs` with markers | Exactly DESCRIPTION's Imports and Suggests (and Depends), as nixpkgs names. `grow` adds names between the `compendium:rpkgs` markers; leave them in place. |
| `devOnly` | Tools for working on the code: in the shell, not in DESCRIPTION, not in the image. |
| `system_packages` | Programs besides R packages (Quarto; add a TeX distribution, Python, command-line tools here). They go into the image too. |
| `LANG`, `LC_ALL`, `LOCALE_ARCHIVE` | One UTF-8 locale everywhere, so text sorts and parses the same. glibc (Linux) needs `LOCALE_ARCHIVE`; macOS has locales built in, so it is set on Linux only. |
| `R_LIBS_USER` | Switches off the personal library (`~/R/...`), so a package installed outside Nix cannot load by accident. It is set in the shell, not in a project `.Rprofile`, because Quarto runs R from the notebook's folder, where a project `.Rprofile` is not read. |
| The returned set | `shell.nix` selects `.shell`; `container.nix` uses `pkgs`, `rpkgs` and `system_packages`; `grow`, `add` and `audit` rely on these five names. Keep the shape. |

`shell.nix` is one line, `(import ./default.nix { }).shell`, so `nix-shell`
and direnv enter the same shell. `.envrc` holds `use nix`.

## Adding an R package

1. Add it to DESCRIPTION: **Imports** if code in `R/` uses it, otherwise
   **Suggests** (packages used only by notebooks, tests, the pipeline or the
   data-raw scripts). In a small compendium everything is Suggests.
2. Add its nixpkgs name to `rpkgs` in `default.nix`, between the markers.
   The name is the R name with `.` replaced by `_` (`data.table` is
   `data_table`). Bioconductor packages are in the same `rPackages` set.
3. Leave the shell and re-enter it.
4. At large size, rebuild the image (`nix-build container.nix -o result-image`).

Check that the package exists and builds at the pin before adding it:

```sh
nix-instantiate --eval -E '(import ./default.nix { }).pkgs.rPackages.data_table.version'
nix-instantiate --eval -E '(import ./default.nix { system = "aarch64-darwin"; }).pkgs.rPackages.data_table.meta.broken'
nix-instantiate default.nix -A shell --argstr system x86_64-linux     # fails on a broken package
nix-instantiate default.nix -A shell --argstr system aarch64-darwin
```

Base packages (`base`, `compiler`, `datasets`, `graphics`, `grDevices`,
`grid`, `methods`, `parallel`, `splines`, `stats`, `stats4`, `tcltk`, `tools`,
`utils`) come with R and need no entry. **Recommended packages do need one**
(`Matrix`, `MASS`, `survival`, `lattice`, `nlme`, `mgcv`, `cluster`, `boot`,
`class`, `codetools`, `foreign`, `KernSmooth`, `nnet`, `rpart`, `spatial`):
nixpkgs builds R without them, and the shell is `pkgs.R` plus `rpkgs`. The
image's R wrapper adds them, so an undeclared one can load in the image and
fail in the shell. List every package the code loads.

A developer tool (for example `visNetwork` for `targets::tar_visnetwork()`,
`styler`, `lintr`) goes into `devOnly` only: not DESCRIPTION, not `rpkgs`.

Python or command-line tools go into `system_packages`, for example
`(pkgs.python3.withPackages (ps: [ ps.numpy ]))` for reticulate, never pip or
conda.

## Packages nixpkgs lacks, and patches

A package that is not in nixpkgs (GitHub, a development version) or that needs
a fix goes into the package set itself, through an overlay that overrides
`rPackages`. Then `rpkgs` lists it like any other package, and every package
that depends on it links this one copy instead of the stock one.

```nix
  # Packages from outside nixpkgs, or patched, go into rPackages itself, so
  # every dependent links this one copy and rpkgs can list them by name.
  rOverrides = final: prev: {
    rPackages = prev.rPackages.override {
      overrides = {
        # Not on CRAN or Bioconductor: built from a fixed GitHub commit.
        somepkg = prev.rPackages.buildRPackage {
          pname = "somepkg";
          version = "0.3.1";
          src = prev.fetchFromGitHub {
            owner = "some-owner";
            repo = "somepkg";
            rev = "<full commit hash>";
            hash = prev.lib.fakeHash; # build once: Nix prints the real hash
          };
          # Its Imports, Depends and LinkingTo, as nixpkgs names.
          propagatedBuildInputs = with final.rPackages; [ vegan ];
        };

        # Patch: <what is wrong; link to the upstream issue>.
        # Drop it when <the pin has a version with the fix>.
        vegan = prev.rPackages.vegan.overrideAttrs (old: {
          postPatch = (old.postPatch or "") + ''
            substituteInPlace R/somefile.R --replace-fail 'old text' 'new text'
          '';
        });
      };
    };
  };
```

Add it to the import: `overlays = [ quartoPandocFix rOverrides ];`, then list
`somepkg` in DESCRIPTION and in `rpkgs`. Pin the GitHub source by full commit
hash, never a branch name. This pattern was checked at the pin by evaluation
only (nothing was built): a CRAN package that depends on the overridden package
links the override.

Rules for patches:
- Use `--replace-fail`, so the build stops loudly when upstream changes the
  patched text, instead of silently doing nothing.
- Put a comment above each patch: what it fixes, the upstream issue, and the
  condition for dropping it.
- Prefer moving the pin over patching when a fixed version exists on a branch
  with binaries for both platforms.

### The template's own patch: quartoPandocFix

Every nixpkgs 26.05 commit pairs Quarto 1.9.37 with pandoc 3.7.0.2, and Quarto
1.9 passes a pandoc 3.8 option, so every HTML render stops with
`Unknown option "syntax-highlighting"` (nixpkgs issue 519484). The fix (nixpkgs
PR 569134) is on master but not backported to 26.05. The template carries it as
the `quartoPandocFix` overlay, using `substituteInPlace --replace-fail` on
Quarto's files. **Drop the overlay when the pin moves to nixpkgs 26.11 or
later.**

Costs of the overlay: Quarto is built locally (a quick repackage, not a
compile) instead of fetched, and so is anything that depends on it, such as
the R package `quarto`. The patched Quarto was built and used on Linux; on
macOS it evaluates, but the build has not been run yet.

## Moving the pin

1. Pick a commit with binaries for both platforms. The template uses the head
   of `nixpkgs-26.05-darwin`, a channel branch that advances only after the
   macOS builds pass; Linux binaries for that commit were in the cache too.
   `git ls-remote https://github.com/NixOS/nixpkgs refs/heads/nixpkgs-26.05-darwin`
   prints the head.
2. Compute the hash:
   `nix-prefetch-url --unpack https://github.com/NixOS/nixpkgs/archive/<rev>.tar.gz`.
3. Put both into `default.nix`.
4. Evaluate for both platforms (the `nix-instantiate ... --argstr system`
   commands above). A broken package stops the evaluation with "is marked as
   broken".
5. Review the overlays: drop those whose drop condition is met; a
   `--replace-fail` that no longer matches fails the build and must be
   revisited.
6. Re-enter the shell, run the tests, re-render the notebooks. At large size,
   rerun the whole pipeline: targets does not track package versions, so run
   `targets::tar_invalidate(everything())` and then `targets::tar_make()`.
   Rebuild the image.
7. Commit with the date and the reason in the message ("Move nixpkgs pin to
   <branch> <date>: <reason>").

Other sources of pins, such as the rix project's `rstats-on-nix` nixpkgs
fork and its binary cache, are not covered or tested by this skill. The
templates were verified only against upstream nixpkgs and cache.nixos.org.

## A package broken on one platform

Never drop a package silently on one platform. In order of preference:
1. a pin where it builds on both platforms;
2. a fix through the `rOverrides` overlay;
3. as a last resort, add it outside the markers with
   `pkgs.lib.optionals pkgs.stdenv.isLinux [ pkgs.rPackages.somepkg ]` and say
   in the README which platform lacks it. The audit then reports
   `PKG_MISSING_IN_NIX` (an error) for it. That finding is the one accepted
   exception: leave it, and do not move the name between the markers, which
   would break the other platform's shell again (see
   [auditing](auditing.md)).

## macOS notes

- macOS on Apple Silicon (aarch64-darwin) is supported. With this pin, R,
  Quarto (before the patch) and the small template's packages were in the
  binary cache for aarch64-darwin, and the shells evaluate for both platforms.
  The macOS shell has not yet been built end to end for this version: the
  skill repository's `e2e-macos` CI job does that (every size: shell, tests,
  `R CMD check`, pipeline, notebooks, audit) but has not run on GitHub yet.
  On x86_64-linux the same end-to-end script passed locally on 2026-12-02.
- `LOCALE_ARCHIVE` is set on Linux only, by design.
- The macOS store has the same package versions as Linux but different builds,
  so floating-point results may differ in the last digits.
- The container image is for x86_64-linux; on a Mac it needs a Linux builder.
  See [container and HPC](container-and-hpc.md).

## Caveats

- **R startup files.** The shell switches off the personal library, but R
  still reads `~/.Renviron` and `~/.Rprofile`. If they set `R_LIBS`,
  `R_LIBS_USER` or call `.libPaths()`, R can load packages from outside Nix.
  The `.libPaths()` check above catches this. Fix the files, or start R with
  `R_ENVIRON_USER=/dev/null R_PROFILE_USER=/dev/null`. The container image
  sets both, so a cluster user's settings never apply inside it.
- **Garbage collection** can remove an environment that is not in use; the
  next `nix-shell` downloads it again.
- `rix` users: a rix-generated `default.nix` returns a single shell, which
  `container.nix` cannot reuse. The audit reports `ENV_SINGLE_SHELL`; see
  [auditing](auditing.md) for the conversion.
