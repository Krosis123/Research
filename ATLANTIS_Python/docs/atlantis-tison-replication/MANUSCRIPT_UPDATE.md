# Comparative manuscript addendum

## Exact replication before speed comparison

We replicated the four original ATLANTIS case-study models using the archived weights, update tables, mutation definitions, fate rules and initial-state lists. The original 11-node system was a full-state deterministic and stochastic verification test. The 16-node system supported complete deterministic enumeration in all eight reported conditions. The 201-node colorectal and HCT-116 tasks used 10,000 archived starts per replicate and yielded finite-horizon empirical proportions. Unresolved initial states were kept explicit. The provider sources determine the paper baseline, and a same-host MATLAB R2016a run provides a separately measured reference. TISON is represented by a capability and availability audit because no runnable on-premise engine was distributed in the inspected release. [Protocols](SOURCES.md) · [Case-by-case results](CASE_STUDY_REPLICATION.md)

## Results and methodological implications

Identical original starts produce matching small-case attractor identities and basin sizes in the tested implementations. Python CPU trajectories outperform direct GPU quantum simulation on the matched discovery workloads tested here. The phase-verified coherent yeast trajectory is a separate demonstration of reversible simulation. The 924-gene E. coli case extends the biological benchmarks with a certified full-basin fixed point and a measurable local-circuit workload. Its feed-forward graph makes it an effective control and gives classical exact methods a structural advantage. [MATLAB and TISON comparison](ATLANTIS_TISON_COMPARISON.md) · [E. coli flagship](../competitive-attractors/ecoli924/RESULTS.md)

Exact historical reproduction also surfaces two prior-reporting discrepancies. The three-list colorectal workbook average differs from the main text's final normal-proliferation percentage. HCT-116 chart formulas duplicate one replicate and omit another. We present those aggregates and an equal-weight alternative. We preserve the published sensitivity measurements and distinguish them from simulated fate ratios. These findings affect research reproducibility and the wording of claims. [Independent calculations](independent-verification.json)

## Limitations and release scope

The comparison uses one host, short controlled scalability workloads and bounded replay of expensive original tasks. This suite establishes largest successfully executed configurations at those settings. TISON requires an author-distributed local engine for a same-host comparison. Large-noise-model results require the original server-scale memory, a separately validated exact stochastic method or the original saved state distribution. The results substantiate reproducible engineering and numerical comparisons. Practical quantum advantage and mathematical novelty remain unestablished.
