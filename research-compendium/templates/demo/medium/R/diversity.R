# Functions in R/ are shared by the notebooks in analysis/ (loaded with
# pkgload::load_all()), the pipeline (tar_source()) and the tests in
# tests/testthat/. The roxygen comments below generate man/; after editing them
# run roxygen2::roxygenise() in the shell. Calls to vegan use `vegan::` so they
# also work when the file is only sourced, as tar_source() does.

#' Shannon diversity per site
#'
#' @param counts A numeric matrix of counts with sites in rows (named) and
#'   species in columns.
#'
#' @return A data frame with one row per site and the columns `site` and
#'   `shannon` (the Shannon index, natural logarithm).
#'
#' @export
#' @examples
#' counts <- matrix(c(10, 5, 1, 2, 8, 9), nrow = 2, byrow = TRUE,
#'                  dimnames = list(c("a", "b"), c("sp1", "sp2", "sp3")))
#' alpha_shannon(counts)
alpha_shannon <- function(counts) {
  data.frame(
    site = rownames(counts),
    shannon = as.numeric(vegan::diversity(counts, index = "shannon")),
    stringsAsFactors = FALSE
  )
}

#' Bray-Curtis dissimilarity between sites
#'
#' @inheritParams alpha_shannon
#'
#' @return A `dist` object with the Bray-Curtis dissimilarity between every
#'   pair of sites.
#'
#' @export
#' @examples
#' counts <- matrix(c(10, 5, 1, 2, 8, 9, 4, 4, 4), nrow = 3, byrow = TRUE,
#'                  dimnames = list(c("a", "b", "c"), c("sp1", "sp2", "sp3")))
#' beta_bray(counts)
beta_bray <- function(counts) {
  vegan::vegdist(counts, method = "bray")
}

#' Test the effect of the treatment on community composition
#'
#' Runs a PERMANOVA of the dissimilarities on the treatment. The p-value comes
#' from random permutations: call `set.seed()` first for a repeatable value.
#'
#' @param d A `dist` object, for example from [beta_bray()].
#' @param samples A data frame with one row per site, in the order of `d`, and
#'   the column `treatment`.
#'
#' @return A data frame with one row per model term and the columns `term`,
#'   `Df`, `SumOfSqs`, `R2`, `F` and `Pr(>F)`, as in [vegan::adonis2()]. The last
#'   two are `NA` for the residual and total rows.
#'
#' @export
#' @examples
#' counts <- matrix(c(10, 5, 1, 12, 4, 2, 11, 6, 1, 9, 5, 2,
#'                     2, 8, 9, 1, 9, 10, 3, 7, 8, 2, 10, 9),
#'                   nrow = 8, byrow = TRUE,
#'                   dimnames = list(letters[1:8], c("sp1", "sp2", "sp3")))
#' samples <- data.frame(site = letters[1:8], treatment = rep(c("x", "y"), each = 4))
#' set.seed(1)
#' test_treatment(beta_bray(counts), samples)
test_treatment <- function(d, samples) {
  # adonis2() pairs rows by position, not by name: a different order would
  # silently test the wrong sites, so check it.
  if (!identical(attr(d, "Labels"), as.character(samples$site))) {
    stop("the sites of `d` and `samples` differ or are in a different order",
         call. = FALSE)
  }
  fit <- vegan::adonis2(d ~ treatment, data = samples, permutations = 999)
  # Keep vegan's column names so the table reads like the usual adonis2 output;
  # the term moves from the row names into a column.
  data.frame(term = rownames(fit), fit, row.names = NULL, check.names = FALSE,
             stringsAsFactors = FALSE)
}
