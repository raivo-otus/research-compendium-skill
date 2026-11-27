test_that("object_summary reports class and size", {
  out <- object_summary(mtcars)
  expect_s3_class(out, "data.frame")
  expect_equal(nrow(out), 1L)
  expect_equal(out$class, "data.frame")
  expect_gt(out$size_bytes, 0)
})

test_that("object_summary uses the first class only", {
  x <- structure(list(), class = c("first", "second"))
  expect_equal(object_summary(x)$class, "first")
})
