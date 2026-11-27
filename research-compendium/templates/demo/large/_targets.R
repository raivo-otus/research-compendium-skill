# The pipeline: the shared, expensive steps of the analysis. Run it from the
# project root, inside the Nix shell or the container image:
#   Rscript -e 'targets::tar_make()'
#
# What belongs here: everything after data-raw/make_data.R has built data/
# and every step that is slow or used by more than one notebook (here the
# diversity measures and the PERMANOVA; with real data also filtering,
# normalisation, ordinations and model fits). The pipeline starts from the
# object(s) in data/ and never reads data-raw/, so the raw files need not
# exist where it runs (a cluster, the container).
#
# What does not: the notebooks in analysis/ read finished results with
# targets::tar_read() and do the quick, targeted work. They are rendered by
# hand, outside the pipeline.
#
# Targets are named for what they hold, each returns one object, and the work
# itself lives in documented, tested functions in R/.

library(targets)

# Number of parallel workers: COMPENDIUM_WORKERS if set (the hpc job scripts
# set it from the cores the job was given), otherwise half of this machine's
# cores (detectCores() can return NA). The count only decides how fast the
# pipeline runs, never what it computes: no target uses it, so it is not part
# of any target's hash and changing it never reruns anything.
workers <- Sys.getenv("COMPENDIUM_WORKERS")
workers <- if (nzchar(workers)) {
  suppressWarnings(as.integer(workers))
} else {
  max(1L, parallel::detectCores() %/% 2L, na.rm = TRUE)
}
if (is.na(workers) || workers < 1L) {
  stop("COMPENDIUM_WORKERS must be a whole number of at least 1", call. = FALSE)
}

tar_option_set(controller = crew::crew_controller_local(workers = workers))

# Load the functions in R/, the same ones the notebooks and tests use.
tar_source()

list(
  # The analysis-ready data built by data-raw/make_data.R. As a file target
  # its contents are hashed, so rebuilding data/ reruns what depends on it.
  tar_target(data_file, "data/dataset.rds", format = "file"),
  # A list: counts (sites x species matrix) and samples (one row per site).
  tar_target(dataset, readRDS(data_file)),
  tar_target(alpha, alpha_shannon(dataset$counts)),
  tar_target(beta, beta_bray(dataset$counts)),
  # The PERMANOVA permutes at random. targets gives every target its own seed,
  # derived from the target's name, so the result is the same on every run.
  tar_target(permanova, test_treatment(beta, dataset$samples))
)
