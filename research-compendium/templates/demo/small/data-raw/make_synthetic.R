# Write a synthetic community data set, then build data/ from it with the same
# script as real data would use. It is a worked example: 24 sites, 30 species
# (sp01 to sp30), counts drawn from a negative binomial, and a treatment that
# raises the abundance of five species. Replace it with your own data.
#
# Run from the project root, inside the Nix shell:
#   Rscript data-raw/make_synthetic.R
#
# The files are never committed (data-raw/ is ignored except scripts): the
# seed makes every run write the same files, so the script is the record.

if (!file.exists("DESCRIPTION")) {
  stop("run this script from the project root (the folder with DESCRIPTION)",
       call. = FALSE)
}

set.seed(1)
n_sites <- 24
n_species <- 30
sites <- sprintf("site%02d", seq_len(n_sites))
species <- sprintf("sp%02d", seq_len(n_species))
treatment <- rep(c("control", "treated"), each = n_sites / 2)

# Each species has its own mean abundance. The treatment multiplies the mean of
# sp01 to sp05 by 4, which is the signal the analysis should find.
base_mean <- rlnorm(n_species, meanlog = 2, sdlog = 0.8)
mu <- matrix(base_mean, nrow = n_sites, ncol = n_species, byrow = TRUE)
mu[treatment == "treated", 1:5] <- mu[treatment == "treated", 1:5] * 4

# size is the dispersion: a small value gives the overdispersed counts that
# real community data show.
counts <- matrix(rnbinom(n_sites * n_species, mu = mu, size = 2),
                 nrow = n_sites, ncol = n_species)
counts <- data.frame(site = sites, counts)
names(counts)[-1] <- species
samples <- data.frame(site = sites, treatment = treatment)

raw <- c(counts = "data-raw/counts.csv", samples = "data-raw/samples.csv")
new <- list(counts = counts, samples = samples)
tmp <- vapply(names(raw), function(k) {
  f <- tempfile(fileext = ".csv")
  write.csv(new[[k]], f, row.names = FALSE)
  f
}, character(1))

# Never overwrite real data: raw files are not in git, so an overwritten file
# is gone. An existing file is replaced only if it is this synthetic data.
for (k in names(raw)) {
  if (file.exists(raw[[k]]) &&
      unname(tools::md5sum(raw[[k]])) != unname(tools::md5sum(tmp[[k]]))) {
    stop(raw[[k]], " exists and is not the synthetic data; move it out of ",
         "data-raw/ before running this script.", call. = FALSE)
  }
}
for (k in names(raw)) {
  if (!file.copy(tmp[[k]], raw[[k]], overwrite = TRUE)) {
    stop("could not write ", raw[[k]], call. = FALSE)
  }
}
message("wrote ", raw[["counts"]], " and ", raw[["samples"]],
        " (synthetic, ", n_sites, " sites, ", n_species, " species)")

source("data-raw/make_data.R")
