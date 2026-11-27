# Build the analysis-ready data from the raw input(s).
#
#   data-raw/raw.csv (not tracked)  ->  this script  ->  data/dataset.rds
#
# Run from the project root, inside the Nix shell:
#   Rscript data-raw/make_data.R
#
# This is the one place where raw files are read, cleaned and joined.
# Notebooks (and the pipeline of a large compendium) start from data/ and
# never read data-raw/, so treat data/ as read-only output of this script.
# The script is run by hand, so the raw files only need to exist where it
# runs.

if (!file.exists("DESCRIPTION")) {
  stop("run this script from the project root (the folder with DESCRIPTION)",
       call. = FALSE)
}

raw_file <- "data-raw/raw.csv"
if (!file.exists(raw_file)) {
  stop(raw_file, " not found. Put the raw data in data-raw/ ",
       "(see data-raw/README.md), or run Rscript data-raw/make_synthetic.R ",
       "to build a synthetic stand-in for test runs.", call. = FALSE)
}

raw <- read.csv(raw_file, stringsAsFactors = FALSE)

# Replace with the real construction steps (types, recoding, joins, checks).
dataset <- raw
dataset$group <- factor(dataset$group)

dir.create("data", showWarnings = FALSE)
saveRDS(dataset, "data/dataset.rds")
message("wrote data/dataset.rds (", nrow(dataset), " rows)")
