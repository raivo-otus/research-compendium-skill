# Entry point for `nix-shell` and direnv (`use nix`). The environment itself
# is defined in default.nix, so every other user of it (CI, the container
# image of a large compendium) gets exactly the same packages.
(import ./default.nix { }).shell
