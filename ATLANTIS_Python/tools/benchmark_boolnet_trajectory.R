args <- commandArgs(trailingOnly=TRUE)
suppressPackageStartupMessages(library(BoolNet))
suppressPackageStartupMessages(library(jsonlite))
elapsed <- function() proc.time()[["elapsed"]]
start <- elapsed()
network <- loadNetwork(args[1], symbolic=FALSE)
initial <- as.matrix(read.table(args[2],sep=",",colClasses="integer"))
ticks <- as.integer(args[3])
n <- ncol(initial)
genes <- sprintf("x%d",seq_len(n)-1)
to_internal <- match(network$genes, genes)
to_external <- match(genes, network$genes)
stopifnot(length(to_internal)==n, !anyNA(to_internal), !anyNA(to_external))
setup <- elapsed()-start
con <- file(args[4],"wb")
times <- numeric(2)
for (pass in seq_len(2)) {
    begun <- elapsed()
    path <- vector("list", ticks+1)
    path[[1]] <- initial
    current <- initial[,to_internal,drop=FALSE]
    for(k in seq_len(ticks)) {
        following <- matrix(0L,nrow=nrow(current),ncol=n)
        for(i in seq_len(nrow(current))) {
            following[i,] <- stateTransition(network, current[i,], type="synchronous")
        }
        current <- following
        path[[k+1]] <- current[,to_external,drop=FALSE]
    }
    times[pass] <- elapsed()-begun
    for(frame in path) writeBin(as.raw(t(frame)), con)
}
close(con)
cat(toJSON(list(version=as.character(packageVersion("BoolNet")), setup_s=setup,
                cold_s=times[1],warm_s=times[2]),auto_unbox=TRUE,digits=NA))
