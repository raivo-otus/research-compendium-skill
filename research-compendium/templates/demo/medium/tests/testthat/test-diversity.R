# A tiny fixed matrix: no randomness in the data, so the expected values can be
# worked out by hand. Row "a" has one species only, so its Shannon index is 0;
# row "b" has two equally abundant species, so it is log(2).
counts <- matrix(
  c(5, 0, 0,
    3, 3, 0,
    9, 1, 0,
    1, 8, 2,
    0, 6, 5,
    1, 9, 1),
  nrow = 6, byrow = TRUE,
  dimnames = list(letters[1:6], c("sp1", "sp2", "sp3"))
)
samples <- data.frame(site = letters[1:6], treatment = rep(c("x", "y"), each = 3))

test_that("alpha_shannon returns one value per site", {
  out <- alpha_shannon(counts)
  expect_s3_class(out, "data.frame")
  expect_named(out, c("site", "shannon"))
  expect_equal(out$site, letters[1:6])
  expect_equal(out$shannon[1:2], c(0, log(2)))
})

test_that("beta_bray returns a dist over the sites", {
  d <- beta_bray(counts)
  expect_s3_class(d, "dist")
  expect_equal(attr(d, "Labels"), letters[1:6])
  # a and b share only sp1: 1 - 2 * min(5, 3) / (5 + 6) = 5 / 11
  expect_equal(as.matrix(d)["a", "b"], 5 / 11)
})

test_that("test_treatment returns a tidy PERMANOVA table", {
  # The p-value is random (999 permutations), so only its structure is tested.
  set.seed(1)
  out <- test_treatment(beta_bray(counts), samples)
  expect_named(out, c("term", "Df", "SumOfSqs", "R2", "F", "Pr(>F)"))
  expect_equal(out$term, c("Model", "Residual", "Total"))
  expect_equal(out$Df, c(1, 4, 5))
  expect_gt(out$F[1], 0)
  expect_true(out[["Pr(>F)"]][1] > 0 && out[["Pr(>F)"]][1] <= 1)
  expect_true(all(is.na(out[["Pr(>F)"]][2:3])))
})

test_that("test_treatment refuses sites in a different order", {
  expect_error(
    test_treatment(beta_bray(counts), samples[6:1, ]),
    "different order"
  )
})
