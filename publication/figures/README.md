# Reproduce the figures

From the repository root, run python ATLANTIS_Python/tools/make_review_figures.py publication/figures --docs ATLANTIS_Python/docs. This produces the nine figure pairs from the covered trials and audited resource summaries. The publication archive includes the rendered SVG and PDF figures. The working checkout keeps generated PDFs outside Git. Source definitions and panel-specific caveats are mapped in the supplementary document.

The cold plot uses raw Phase 10A repetition times and quartiles. Phase 9C success panels use independently verified hits and reported per-arm Wilson intervals. The scalability plot distinguishes finished GPU execution, compilation and resource rejection. The architecture figure shows local and global modes separately.
