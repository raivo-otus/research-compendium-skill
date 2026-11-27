# The software environment of this compendium: R, the R packages and Quarto,
# all from one pinned nixpkgs commit, so every machine and CI run uses the
# same versions.
#
# Change it only here and in DESCRIPTION, then re-enter the shell. Do not
# install packages from R: anything installed outside this file is missing
# for everyone else.
#
# A function of `system` so the same file can be evaluated for another
# platform (for example checking aarch64-darwin from Linux, or building a
# Linux image on macOS). shell.nix uses the current machine.
{ system ? builtins.currentSystem }:

let
  # nixpkgs pinned by commit and content hash: the commit fixes every package
  # version, and fetchTarball refuses a download whose hash differs.
  # Moving the pin is a deliberate change: note the date and the reason in
  # the commit message, and re-run everything.
  pkgs = import (fetchTarball {
    url = "https://github.com/NixOS/nixpkgs/archive/{{nixpkgs_rev}}.tar.gz";
    sha256 = "{{nixpkgs_sha256}}";
  }) {
    inherit system;
    # An empty config, so a machine's own nixpkgs settings (NIXPKGS_CONFIG or
    # ~/.config/nixpkgs/config.nix: allowBroken, packageOverrides, ...) can
    # never change this environment.
    config = { };
    overlays = [ quartoPandocFix ];
  };

  # Patch: nixpkgs 26.05 pairs Quarto 1.9 with pandoc 3.7, but Quarto 1.9
  # passes pandoc 3.8's `syntax-highlighting` option, so every HTML render
  # stops with "Unknown option". This applies the fix nixpkgs made later
  # (nixpkgs PR 569134). It is an overlay so everything using pkgs.quarto
  # gets the same copy. Drop it when the pin moves to nixpkgs 26.11 or later;
  # --replace-fail stops the build if the patched text ever changes.
  quartoPandocFix = final: prev: {
    quarto = prev.quarto.overrideAttrs (old: {
      postInstall = (old.postInstall or "") + ''
        substituteInPlace $out/bin/quarto.js \
          --replace-fail 'kSyntaxHighlighting = "syntax-highlighting";' 'kSyntaxHighlighting = "highlight-style";' \
          --replace-fail 'cmd.push("--syntax-highlighting");' 'cmd.push("--highlight-style");' \
          --replace-fail '"--syntax-highlighting",' '"--highlight-style",'
        substituteInPlace $out/share/filters/modules/jog.lua \
          --replace-fail "elseif tp == 'pandoc TableHead'" "elseif tp == 'pandoc TableBody' or tp == 'TableBody' then element.head = jogger(element.head); element.body = jogger(element.body) elseif tp == 'pandoc TableHead'"
      '';
    });
  };

  # R packages the project uses: exactly DESCRIPTION's Imports + Suggests,
  # written as nixpkgs attribute names (a `.` in an R name becomes `_`, so
  # data.table is data_table). Keep the two lists in step. The marker
  # comments let the compendium tool add packages; leave them in place.
  rpkgs = builtins.attrValues {
    inherit (pkgs.rPackages)
      # compendium:rpkgs-begin
{{rpkgs_block}}
      # compendium:rpkgs-end
      ;
  };

  # Tools for working on the code (editor support, documentation). They are
  # in the shell but not in DESCRIPTION, and stay out of any container image.
  devOnly = builtins.attrValues {
    inherit (pkgs.rPackages)
      languageserver
      roxygen2
      ;
  };

  # Programs the analysis runs, besides the R packages.
  system_packages = [
    pkgs.R
    pkgs.quarto
  ];

  shell = pkgs.mkShell {
    buildInputs = rpkgs ++ devOnly ++ system_packages;

    # A UTF-8 locale everywhere, so text is read, sorted and written the
    # same way on every machine.
    LANG = "en_US.UTF-8";
    LC_ALL = "en_US.UTF-8";

    # Switch off the personal R library (~/R/...), so a package installed
    # outside Nix can never be loaded by accident. This is set here and not
    # in a project .Rprofile because Quarto runs R from the notebook's
    # folder, where a project .Rprofile is not read.
    R_LIBS_USER = "/dev/null/disabled-user-library";

    # glibc (Linux) finds locales only through LOCALE_ARCHIVE; macOS has
    # them built in.
    LOCALE_ARCHIVE = pkgs.lib.optionalString pkgs.stdenv.isLinux
      "${pkgs.glibcLocales}/lib/locale/locale-archive";
  };
in
{
  inherit pkgs rpkgs devOnly system_packages shell;
}
