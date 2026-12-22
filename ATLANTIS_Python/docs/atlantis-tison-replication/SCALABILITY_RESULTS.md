# Matched network scalability

Each accepted row uses eight inputs drawn from seed 18817 and eight synchronous updates on the same model and fixed inputs. All methods return every update and undergo independent coordinate-by-coordinate replay. Approximate names in the first column refer to the requested size bands. The Boolean variable count includes fixed inputs. The 572- and 924-gene counts are RefSeq-mapped protein-coding targets and have separate source audits. The 760-variable skin model uses threshold-encoded, spatially repeated biological variables. All other entries in the sizes column are Boolean variable counts. [Run-level records](benchmark-runs.csv) · [Scaling plot](network-scalability.svg)

| Workload | Boolean variables | Verified coding targets | CPU cold / warm | CUDA cold / warm | Direct quantum cold / warm | GPU circuits per pass | Largest submitted circuit | Native gates / max depth | Direct peak device MiB |
|---|---:|---:|---|---|---|---:|---:|---|---:|
| Yeast | 11 | — | 0.0013 / 0.0010 s | 0.448 / 0.0008 s | 1.239 / 0.601 s | 127 | 13 | 142 / 104 | 2,011 |
| MCF-7 | 16 | — | 0.0067 / 0.0066 s | 0.821 / 0.0036 s | 3.849 / 2.577 s | 168 | 15 | 1,446 / 662 | 2,056 |
| MAPK cancer cell fate | 53 | — | 0.0007 / 0.0006 s | 0.641 / 0.0007 s | 1.670 / 1.215 s | 328 | 12 | 195 / 58 | 1,796 |
| T-cell receptor signaling | 101 | — | 0.0012 / 0.0011 s | 0.546 / 0.0007 s | 1.754 / 1.053 s | 322 | 12 | 176 / 9 | 1,800 |
| Colorectal model | 201 | — | 0.108 / 0.118 s | 0.835 / 0.0174 s | 12.538 / 11.350 s | 2,676 | 16 | 2,719 / 445 | 1,096 |
| Epidermis | 300 | — | 0.0091 / 0.0087 s | 0.505 / 0.0013 s | 17.643 / 17.492 s | 3,966 | 16 | 6,502 / 110 | 1,808 |
| iMC1010v1 E. coli | 720 | 572 | 0.0164 / 0.0151 s | 0.510 / 0.0008 s | 4.526 / 4.086 s | 1,096 | 12 | 1,216 / 25 | 1,794 |
| Epidermis 2D | 760 | — | 0.0354 / 0.0349 s | 0.724 / 0.0023 s | 49.993 / 47.358 s | 7,855 | 19 | 25,963 / 527 | 1,945 |
| Multicellular rheumatoid arthritis | 1,076 | — | 0.0340 / 0.0347 s | 0.608 / 0.0014 s | 22.597 / 21.307 s | 3,361 | 25 | 2,560 / 69 | 2,425 |
| Expanded E. coli | 1,087 | 924 | 0.0247 / 0.0261 s | 0.640 / 0.0009 s | 7.231 / 7.712 s | 1,666 | 12 | 1,879 / 25 | 1,705 |

The gate counts and maximum depth describe the compiled local circuit bodies available to the runner. Device peaks include background use. The fastest cold method on this short panel was vectorized CPU. Native CUDA led warm throughput on larger cases. Cold and warm direct runs still execute fresh quantum circuits. They use classical scheduling and solution assembly, with zero classical regulatory-rule fallback for every accepted row. The colorectal GPU row uses the truth-table-to-ANF adapter after the first DNF export hit a compiler budget. All three colorectal update histories have the same reference hash. [Scale resources and rejected configurations](raw)

## Largest successful workloads

| Tool or method | Largest demonstrated in this comparison | Workload and outcome |
|---|---|---|
| Original MATLAB ATLANTIS | 201 variables | Bounded matched 128-start trajectories. Original paper also reports 201-variable runs with 10,000 starts per list on its hardware. |
| TISON | No same-host benchmark | Hosted analysis is documented. Local engine availability prevents a controlled capacity measurement. |
| Python CPU, native classical CUDA and direct GPU quantum circuits | 1,087 variables, including 924 verified coding targets | Eight starts, eight updates and a fixed point on every start. All time-step coordinates match. Separate strict RTX 4060 results from the earlier flagship run cover 4,096 starts and an independent completeness certificate. |
| Direct GPU quantum circuits on a larger recurrent model | 1,076 variables | The present eight-update benchmark matches every frame, with eight trajectories unresolved at that short horizon. The validated longer historical run independently verified a period-130 cycle. |
| Coherent GPU evolution | 16 independent input wires on the 16-node MCF-7 case | 176 total reversible-circuit wires, 10 updates and 65,536 amplitudes verified. Yeast reached 16 updates with 11 independent inputs and 187 total wires. |

The 720-variable export reconstructed byte for byte from the publisher's iMC1010v1 workbook and the previously audited boundaries. The 1,087-variable export contains 935 rule targets and 152 inputs. The earlier 924-gene result gives 4,096 verified trajectories and one exact fixed point. The 1,076-variable model includes repeated molecular contexts and has 853 regulated coordinates rather than a verified matching distinct-gene count. None of these size observations establishes a hard software maximum. [572-gene audit](../distinct-gene-gpu/README.md) · [924-gene benchmark](../competitive-attractors/ecoli924/RESULTS.md) · [Multicellular model verification](../biological-gpu-scaling/README.md)
