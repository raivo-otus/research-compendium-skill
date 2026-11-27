# Functions in R/ are shared by the notebooks in analysis/ (loaded with
# pkgload::load_all()) and covered by tests/testthat/. The roxygen comments
# below generate man/ and NAMESPACE: after editing them run
# roxygen2::roxygenise() in the shell. This one is a placeholder; replace it
# with your own functions.

#' Summarise an R object
#'
#' Reports the class and the memory size of an object. It is a small example
#' of a documented, tested function that notebooks can call.
#'
#' @param x Any R object.
#'
#' @return A one-row data frame with the columns `class` (the first class of
#'   `x`) and `size_bytes` (the memory used by `x`, in bytes).
#'
#' @export
#' @examples
#' object_summary(mtcars)
object_summary <- function(x) {
  data.frame(
    class = class(x)[1],
    size_bytes = as.numeric(utils::object.size(x))
  )
}
