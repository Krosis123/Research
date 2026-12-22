args <- commandArgs(trailingOnly = TRUE)
suppressPackageStartupMessages(library(BoolNet))
suppressPackageStartupMessages(library(jsonlite))
period <- as.integer(args[2])
time <- function() proc.time()[["elapsed"]]
start <- time()
network <- loadNetwork(args[1], symbolic=TRUE)
parse_s <- time()-start
start <- time()
output <- getAttractors(network, method="sat.restricted", maxAttractorLength=period, returnTable=FALSE)
solve_s <- time()-start
cycles <- Filter(function(cycle) nrow(cycle) == period, output$attractors)
extract <- function(cycle) {
    columns <- sprintf("x%d", seq_len(ncol(cycle))-1)
    lapply(seq_len(nrow(cycle)), function(row) unlist(cycle[row,columns], use.names=FALSE))
}
cat(toJSON(list(version=as.character(packageVersion("BoolNet")),
                parse_s=parse_s, solve_s=solve_s, complete_count=length(cycles),
                shorter_count=length(output$attractors)-length(cycles),
                cycles=lapply(head(cycles,256), extract)), auto_unbox=TRUE, digits=NA))
