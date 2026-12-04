# Phase 10D search methodology and coverage

The investigation started from the 26 records in publication/literature/index.json and the draft and supplementary proofs at 07d074e. The unit of comparison was a mapping, predicate, guarantee or experiment. A single paper can defeat one claim without implementing the other stages. Search closed on 5 December 2026. This is a targeted adversarial review with iterative citation chasing. Ranked search results and access limits prevent a complete census.

## Search channels and queries

Used web-indexed arXiv, PubMed/PMC, publisher proceedings and journals (Springer, IEEE, ACM, Nature, APS, IJCAI and PLOS), and author repositories at universities. Used scholarly paper search for discovery, then read canonical source pages or manuscripts. OpenAlex records and cited-by queries were used for orientation where available. Bibliographic identity was checked against publisher, proceedings, arXiv or repository metadata. The table records representative search strings, including reformulations used to uncover adjacent areas. Only canonical publications or author copies inform substantive findings.

| Cluster | Representative search strings | Decisive inclusions |
|---|---|---|
| Periodic feedback reconstruction | "feedback vertex set" periodic attractor Boolean networks reconstruction; "p-multiplied network" Boolean attractor; dominant vertices Boolean network induced delay; feedback shift register bounded period; Akutsu 2018 feedback vertex sets periodic attractors | Zhang; Zheng; Mori and Akutsu; Akutsu 2018 as an access gap; España et al.; Drobyshev and Bokov |
| Exact cyclic/classical control | Boolean network exact period fixed points of iterates SAT; Boolean network cyclic attractor affine Möbius Gaussian linear algebra; SAT fixed-point count IJCAI; periodic attractor a priori information | Dubrova; Drobyshev and Bokov Lemma 10; Higuchi; Münzner et al. |
| Coherent search over reduced constraints | "feedback vertex" "quantum" attractor Boolean network phase oracle; quantum Grover exact period periodic attractors Boolean network SAT; quantum algorithm occupation problems XORSAT Gaussian elimination exact satisfiability; qubit reduction one-in-three SAT oracle | Mandrà et al.; Paulet et al.; Lu et al.; Campbell et al.; Rossini |
| Definability and synthesis | SAT variable elimination functional substitution; minimal independent support; proof extraction Kissat Kitten; quantum SAT ESOP reduced phase oracle | Eén and Biere; Ivrii; Soos and Meel; Fleury and Biere; Assaad et al. |
| Rare basins and validation | Grover GRN predecessor unknown count Weidner; previously discovered attractor suppression finite horizon; bounded model checking lasso; quantum probabilistic model checking bounded reachability; confidence interval for missing basin mass; Good-Turing independent holdout; time-uniform confidence sequence | Weidner; Rossini; BBHT; Biere et al.; Jeon; McAllester and Ortiz; Howard et al. |
| Classical access and approximation | white box Grover SAT tensor networks; MPS discarded Schmidt trace distance error; tensor truncation rare event probability | Stoudenmire and Waintal; Verstraete and Cirac; comparison to ATLANTIS's capped replay |

## Citation chains

- Followed Mori and Akutsu refs. 6, 16/54 and 61 to the 2018 monograph lead, Zhang and Akutsu et al. 2012. Followed Zhang's §3 citation [24] to the earlier Akutsu et al. 1998 method lead. Zheng et al. citing Zhang supplies a verified forward branch. The 2026 dominant-set and local-rule classification preprints supplied new independently identified branches. [Review](https://pmc.ncbi.nlm.nih.gov/articles/PMC9157468/) · [Zhang PDF](https://link.springer.com/content/pdf/10.1155/2007/20180.pdf) · [Zheng](https://pmc.ncbi.nlm.nih.gov/articles/PMC8687213/)
- Followed Rossini refs. 21 and 23 back to the Weidner implementation and protocol. Checked the forward publication from Weidner to Rossini and the linked Rossini Zenodo artifact record. [Rossini](https://pmc.ncbi.nlm.nih.gov/articles/PMC12485557/) · [Weidner](https://pmc.ncbi.nlm.nih.gov/articles/PMC10028428/) · [Artifact](https://doi.org/10.5281/zenodo.15324173)
- Followed Paulet et al. ref. 9 to Mandrà et al.; read the affine reduction and circuit in the full author manuscript. Used Mandrà's terminology to trace the independent Lu et al. RSRA branch, and checked the published Methods and its Grover resource statement. [Paulet](https://www.mdpi.com/2227-7390/11/8/1888) · [Mandrà](https://arxiv.org/abs/1512.00859) · [Lu](https://www.nature.com/articles/s43588-026-01007-8)
- Followed bounded variable elimination forward from Eén and Biere to Fleury and Biere. Followed independent supports from Ivrii et al. to later projected counting and Arjun. The later references corroborate the same mathematical distinctions between a projected set, an independent support and an efficiently recoverable extension. [Eén–Biere](https://fmv.jku.at/papers/EenBiere-SAT05.pdf) · [Fleury–Biere](https://link.springer.com/article/10.1007/s10703-023-00421-2) · [Arjun](https://www.cs.utoronto.ca/~meel/Papers/iccad22.pdf)

## Inclusion and inspection levels

Included records with a directly comparable mathematical endpoint or mechanism, earlier versions that establish priority of a technique, and stronger classical or computational controls. Asynchronous attractors, structural intervention, trap spaces, QMA quantum-state satisfiability, Shor period finding and generic approximate quantum optimization were screened as different endpoints unless needed to explain a boundary. Preprints are labelled separately from peer-reviewed articles. Coexisting arXiv and journal versions are treated as one work. Spot-check suggested literature against canonical sources. Preserve the original 26 metadata records with their original fields. Phase 10D readings of selected seeds are recorded separately in the expanded JSON. A validated identifier attests bibliographic identity, while a full-section reading attests that the actual text at the recorded locator was assessed. It does not attest that every page and supplementary proof was read.

### Inaccessible or partial coverage

| Item | What was accessible and effect |
|---|---|
| Akutsu 2018 monograph | Catalog identifier, contents §§3.5 and 5.1 and Mori–Akutsu §3.1.2 attribution. No direct proof comparison or claim of its precise circuit method. |
| Akutsu, Kosub, Melkman and Tamura 2012 | Institutional metadata and abstract. The bounded-treewidth details are sourced to Mori–Akutsu §4.3. Full IEEE proof not inspected. |
| Akutsu et al. 1998 early FVS reference | Zhang §3 and bibliography identify the lead. Original method text was not inspected. The 2007 full proof supplies the direct comparison. |
| Dubrova–Teslenko | Canonical metadata and abstract, with implementation details via survey. Only the bounded state-transition/loop comparison is used. |
| Lu et al. supplementary §§3c and 4c | Main-text citation and resource statement inspected. The independent reconstruction in §§II–III of Mandrà et al. supports the mathematical precedent without relying on Lu supplementary derivations. |
| OpenAlex and other forward citation indexing | OpenAlex entity was discoverable and the API endpoint failed in this environment. Some forward chains were independently verified through actual article bibliographies. Subscription indexes and code-only artifacts were not exhaustively searched. |

## Navigation and validation

- [Contribution inventory and core decision](ADVERSARIAL_NOVELTY_AUDIT.md)
- [Theorem and implementation comparisons](THEOREM_LEVEL_PRIOR_ART.md)
- [Ranked gap designs](UNEXPLORED_RESEARCH_GAPS.md) and [sortable matrix](PHASE10D_GAP_MATRIX.csv)
- [Publication recommendation](PUBLICATION_GO_NO_GO.md)
- [Expanded BibTeX](PHASE10D_REFERENCES.bib) and [source records and reading levels](PHASE10D_LITERATURE.json)

The separate Phase 10D package contains the audit and supporting source records, with no paper PDFs or external model redistribution. All performance evidence comes from existing validated records.
