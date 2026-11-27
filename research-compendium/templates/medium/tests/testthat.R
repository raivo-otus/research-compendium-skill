# Standard testthat entry point, run by R CMD check. During development run
# testthat::test_local() instead.
library(testthat)
library({{package}})

test_check("{{package}}")
