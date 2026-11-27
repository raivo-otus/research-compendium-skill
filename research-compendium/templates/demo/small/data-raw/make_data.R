# Build the analysis-ready data from the raw inputs.
#
#   data-raw/counts.csv, data-raw/samples.csv (not tracked)
#     ->  this script  ->  data/dataset.rds
#
# Run from the project root, inside the Nix shell:
#   Rscript data-raw/make_data.R
#
# This is the one place where raw files are read, cleaned and joined.
# Notebooks (and the pipeline of a large compendium) start from data/ and
# never read data-raw/, so treat data/ as read-only output of this script.

if (!file.exists("DESCRIPTION")) {
  stop("run this script from the project root (the folder with DESCRIPTION)",
       call. = FALSE)
}

raw_files <- c("data-raw/counts.csv", "data-raw/samples.csv")
missing <- raw_files[!file.exists(raw_files)]
if (length(missing) > 0) {
  stop(paste(missing, collapse = ", "), " not found. Put the raw data in ",
       "data-raw/ (see data-raw/README.md), or run ",
       "Rscript data-raw/make_synthetic.R to build a synthetic stand-in.",
       call. = FALSE)
}

counts <- read.csv(raw_files[1], stringsAsFactors = FALSE)
samples <- read.csv(raw_files[2], stringsAsFactors = FALSE)

# Both tables must describe the same sites in the same order: the analysis
# pairs row i of the counts with row i of the sample table.
if (!identical(counts$site, samples$site)) {
  stop("counts.csv and samples.csv list different sites or a different order",
       call. = FALSE)
}

# A matrix (sites x species) is what vegan expects; the site IDs become its
# row names and leave the sample table as a plain column.
counts_matrix <- as.matrix(counts[, setdiff(names(counts), "site")])
rownames(counts_matrix) <- counts$site
samples$treatment <- factor(samples$treatment, levels = c("control", "treated"))

dataset <- list(counts = counts_matrix, samples = samples)

dir.create("data", showWarnings = FALSE)
saveRDS(dataset, "data/dataset.rds")
message("wrote data/dataset.rds (", nrow(counts_matrix), " sites, ",
        ncol(counts_matrix), " species)")
