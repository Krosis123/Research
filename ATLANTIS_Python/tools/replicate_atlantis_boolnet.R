args <- commandArgs(trailingOnly=TRUE)
suppressPackageStartupMessages(library(BoolNet))
suppressPackageStartupMessages(library(jsonlite))
elapsed <- function() proc.time()[["elapsed"]]
start <- elapsed()
network <- loadNetwork(args[1], symbolic=FALSE)
# Even a forced rule admits either initial bit at time zero in the archived
# exhaustive ATLANTIS experiment. The rule acts at the first update.
network$fixed[] <- -1L
positions <- match(sprintf("v%d",seq_along(network$genes)-1),network$genes)-1
stopifnot(all(!is.na(positions)),length(positions) <= 16)
setup <- elapsed()-start
start <- elapsed()
solved <- getAttractors(network,type="synchronous",method="exhaustive",returnTable=FALSE)
duration <- elapsed()-start
extract <- function(cycle) {
    states <- cycle$involvedStates
    bits <- vapply(seq_len(ncol(states)),function(j) {
        paste((floor(as.numeric(states[1,j])/2^positions) %% 2),collapse="")
    },"")
    list(states=unname(bits),period=length(bits),count=as.integer(cycle$basinSize))
}
rows <- lapply(solved$attractors,extract)
stopifnot(sum(vapply(rows,function(x)x$count,0L))==2^length(positions))
write_json(list(status="complete",mode="BoolNet",version=as.character(packageVersion("BoolNet")),
                starts=2^length(positions),variables=length(positions),preparation_s=setup,
                passes=list(list(seconds=duration)),attractors=rows,unresolved=0),
           args[2], auto_unbox=TRUE,pretty=TRUE)
