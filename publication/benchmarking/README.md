# ATLANTIS comparative benchmarking review

Open the separate benchmarking manuscript, supplement and supervisor presentation in the archive's PDF directory. Their sources live here. The evidence snapshot is b047675 on gpu-quantum-research. The original methods-led draft remains in publication/manuscript/atlantis.tex.

- [Supervisor briefing](SUPERVISOR_BRIEFING.md)
- [Claims and evidence](CLAIMS_EVIDENCE.md)
- [Reviewer objections and responses](REVIEWER_OBJECTIONS.md)
- [Human review and outstanding decisions](HUMAN_REVIEW.md)
- [Second-machine reproduction](SECOND_MACHINE.md)
- [Venue suitability](VENUES.md)

From the repository root, run the following with Matplotlib available and Tectonic on PATH. The script writes regenerated tables, figures and PDFs to the chosen directory.

    python publication/benchmarking/build.py path-to-local-output

For evidence alone use generate.py with an output directory. Evidence filenames and selectors appear in the claims matrix. The full publication archive also carries the eligible audited source snapshot, full Phase 9C event records, model download hashes and the earlier methods-led manuscript source. The archive includes checksum manifests. It is a local working review package for human assessment.
