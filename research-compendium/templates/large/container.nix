# Container image with this compendium's software, to run the pipeline where
# Nix is not installed (a server; a cluster, through Apptainer) and to archive
# the environment with a release. From the project root:
#
#   nix-build container.nix -o result-image
#   docker load < result-image                 # or: podman load < result-image
#   docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/work" {{image_name}}:latest
#
# The last line runs targets::tar_make() on the project in the current folder.
# --user makes the files the pipeline writes yours instead of root's (podman
# without root maps root to you already). Append a command to run something
# else, for example `bash` with `-it`, or `fc-match sans`.
#
# Software only: the image holds R, the R packages and the tools, never the
# project, its data or the targets store. The project folder is mounted at
# /work when the container runs, so data never ends up in an image (which may
# be shared or archived) and one image serves every version of the code.
#
# R, the R packages and Quarto come from default.nix and are not listed again
# here (only what a bare image lacks is added below), so the image has the
# very same builds as the Nix shell: a targets store made in the shell on
# Linux is valid in the image unchanged, and the other way round.
#
# The image is for x86_64-linux. On macOS, nix-build needs a Linux builder
# (see references/container-and-hpc.md in the research-compendium skill). A
# store moved between macOS and the image has the same package versions but
# different builds, so floating-point results may differ in the last digits.
{ system ? "x86_64-linux", tag ? "latest" }:

let
  env = import ./default.nix { inherit system; };

  # R whose site library holds exactly rpkgs from default.nix. The shell's
  # devOnly tools (language server, roxygen2) are left out on purpose.
  rEnv = env.pkgs.rWrapper.override { packages = env.rpkgs; };

  # A bare image has no fonts, and R's graphics devices then fail or draw
  # empty boxes. DejaVu covers the generic families (sans, serif, mono);
  # Liberation adds metric equivalents of Arial, Times New Roman and Courier.
  fonts = [ env.pkgs.dejavu_fonts env.pkgs.liberation_ttf ];

  # fontconfig settings that list only these fonts. makeFontsConf includes
  # /etc/fonts/conf.d by default, which the image lacks; fontconfig's own
  # conf.d is included instead, because its rules map the generic names
  # (sans, serif, monospace) to real fonts. Without them `fc-match sans`, and
  # R, would pick whichever font comes first.
  fontsConf = env.pkgs.makeFontsConf {
    fontDirectories = fonts;
    includes = [ "${env.pkgs.fontconfig.out}/etc/fonts/conf.d" ];
  };
in
env.pkgs.dockerTools.buildLayeredImage {
  name = "{{image_name}}";
  inherit tag;

  contents = [
    rEnv
    env.pkgs.bashInteractive # an interactive shell, and the /bin/sh R's system() calls
    env.pkgs.coreutils
    env.pkgs.cacert # CA certificates, for HTTPS from R and Quarto
    env.pkgs.fontconfig.bin # fc-match, fc-list: check which font a name resolves to
  ]
  # The other programs of default.nix (Quarto, ...). Its R is left out: rEnv
  # wraps that same R, and the two would both claim bin/R.
  ++ builtins.filter (p: p != env.pkgs.R) env.system_packages
  ++ fonts;

  # A bare image has no /tmp. R, Quarto and the fontconfig cache need one that
  # any user can write to, because the container may run under any user id.
  # /work is where the project is mounted.
  extraCommands = ''
    mkdir -p tmp work
    chmod 1777 tmp
  '';

  config = {
    WorkingDir = "/work";
    # Absolute path, so it works even where PATH is reset (Apptainer --cleanenv).
    Cmd = [ "${rEnv}/bin/Rscript" "-e" "targets::tar_make()" ];
    Env = [
      # The same UTF-8 locale as the shell, so text is read, sorted and
      # written the same way. glibc finds it only through LOCALE_ARCHIVE.
      "LANG=en_US.UTF-8"
      "LC_ALL=en_US.UTF-8"
      "LOCALE_ARCHIVE=${env.pkgs.glibcLocales}/lib/locale/locale-archive"
      # Temporary files go to the writable /tmp above (bind a job's local
      # scratch there on a cluster).
      "TMPDIR=/tmp"
      # One thread per BLAS/OpenMP call: the pipeline runs in parallel through
      # its workers (COMPENDIUM_WORKERS), and threads inside every worker on
      # top would oversubscribe the cores. Raise it only together with fewer
      # workers, so workers x threads = cores.
      "OMP_NUM_THREADS=1"
      # As in the shell: a personal R library can never be loaded.
      "R_LIBS_USER=/dev/null/disabled-user-library"
      # R reads ~/.Renviron and ~/.Rprofile at startup, and --cleanenv does
      # not stop that. Apptainer mounts $HOME (CSC's csc-common-bind mounts
      # /users too), and cluster users often set R_LIBS_USER in ~/.Renviron
      # for the site's own R: its packages would come before the image's in
      # .libPaths(). Empty files instead, so the host's settings never apply.
      "R_ENVIRON_USER=/dev/null"
      "R_PROFILE_USER=/dev/null"
      "FONTCONFIG_FILE=${fontsConf}"
      # fontconfig writes its cache there. The default, ~/.cache, is not
      # writable when the container runs as a user without a home (HOME=/).
      "XDG_CACHE_HOME=/tmp/.cache"
      # Programs look for CA certificates in different places; this names the
      # bundle (from cacert above) for all of them.
      "SSL_CERT_FILE=${env.pkgs.cacert}/etc/ssl/certs/ca-bundle.crt"
      # nixpkgs' Quarto runs notebooks with its own R, which has only
      # rmarkdown and knitr. The shell adds every package through
      # R_LIBS_SITE; the image has no such variable, so point Quarto at the R
      # that has the project's packages.
      "QUARTO_R=${rEnv}/bin/R"
    ];
  };
}
