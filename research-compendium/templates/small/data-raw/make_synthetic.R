# Write a small synthetic stand-in for the raw data, then build data/ from it
# with the same script as the real data. CI and anyone without access to the
# real data can then run every step of the analysis.
#
# Run from the project root, inside the Nix shell:
#   Rscript data-raw/make_synthetic.R
#
# The synthetic file is never committed (data-raw/ is ignored except scripts):
# the seed makes every run write the same file, so the script is the record.

if (!file.exists("DESCRIPTION")) {
  stop("run this script from the project root (the folder with DESCRIPTION)",
       call. = FALSE)
}

set.seed(1)
n <- 20
synthetic <- data.frame(
  id = sprintf("s%02d", seq_len(n)),
  group = rep(c("a", "b"), length.out = n),
  value = round(rnorm(n, mean = 10, sd = 2), 2)
)

raw_file <- "data-raw/raw.csv"
tmp <- tempfile(fileext = ".csv")
write.csv(synthetic, tmp, row.names = FALSE)

# Never overwrite real data: raw files are not in git, so an overwritten file
# is gone. An existing raw.csv is replaced only if it is this synthetic data.
if (file.exists(raw_file) &&
    unname(tools::md5sum(raw_file)) != unname(tools::md5sum(tmp))) {
  stop(raw_file, " exists and is not the synthetic data; move it out of ",
       "data-raw/ before running this script.", call. = FALSE)
}
if (!file.copy(tmp, raw_file, overwrite = TRUE)) {
  stop("could not write ", raw_file, call. = FALSE)
}
message("wrote ", raw_file, " (synthetic, ", n, " rows)")

source("data-raw/make_data.R")
