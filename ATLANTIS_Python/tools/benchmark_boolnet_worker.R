args <- commandArgs(trailingOnly = TRUE)
suppressPackageStartupMessages(library(BoolNet))
suppressPackageStartupMessages(library(jsonlite))
period <- as.integer(args[2])
symbolic <- length(args) < 3 || args[3] == "symbolic"
time <- function() proc.time()[["elapsed"]]
start <- time()
network <- loadNetwork(args[1], symbolic=symbolic)
parse_s <- time()-start
start <- time()
output <- getAttractors(network, method="sat.restricted", maxAttractorLength=period, returnTable=FALSE)
solve_s <- time()-start
if (symbolic) {
    cycles <- Filter(function(cycle) nrow(cycle) == period, output$attractors)
    extract <- function(cycle) {
        columns <- sprintf("x%d", seq_len(ncol(cycle))-1)
        lapply(seq_len(nrow(cycle)), function(row) unlist(cycle[row,columns], use.names=FALSE))
    }
} else {
    cycles <- Filter(function(cycle) ncol(cycle$involvedStates) == period, output$attractors)
    places <- match(sprintf("x%d", seq_along(network$genes)-1), network$genes)-1
    extract <- function(cycle) {
        states <- cycle$involvedStates
        lapply(seq_len(ncol(states)), function(j) {
            words <- as.numeric(states[places %/% 32+1,j])
            words[is.na(words)] <- -2^31
            floor(words / 2^(places %% 32)) %% 2
        })
    }
}
cat(toJSON(list(version=as.character(packageVersion("BoolNet")),
                parse_s=parse_s, solve_s=solve_s, loading=if(symbolic) "symbolic" else "truth", complete_count=length(cycles),
                shorter_count=length(output$attractors)-length(cycles),
                cycles=lapply(head(cycles,256), extract)), auto_unbox=TRUE, digits=NA))
