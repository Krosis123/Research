# ATLANTIS publication preparation

The audited application is frozen at the Phase 10A release candidate. This directory contains a provisional researcher-review package. No manuscript or permanent release has been submitted.

| Area | Entry point |
|---|---|
| Manuscript | [LaTeX source](manuscript/atlantis.tex) and [extended supplement](supplementary/SUPPLEMENT.md) |
| Literature | [26-record library](literature/index.json), [BibTeX](bibliography/references.bib) and [prior-art register](literature/NOVELTY_REGISTER.md) |
| Theory | [Fourteen-chapter guide and solutions](theory/STUDY_GUIDE.md) |
| Evidence | [Figure instructions](figures/README.md), [table generator](tables/generate.py) and [claim mapping](supplementary/SUPPLEMENT.md) |
| Reproduction | [Local and second-machine instructions](reproduction/README.md), [test driver](reproduction/reproduce.py) and [checker](reproduction/validate_publication.py) |
| Review | [One-page brief](reviewer_questions/ONE_PAGE.md), [technical briefing](reviewer_questions/SUPERVISOR_TECHNICAL.md), [slides](presentations/supervisor.tex), [57 questions](reviewer_questions/QUESTIONS.md) and [objections](reviewer_questions/OBJECTIONS.md) |
| Submission planning | [Venue fit and requirements](submission/VENUES.md), [prioritized decisions](DECISIONS.md) and [progress ledger](PROGRESS.md) |

To build the PDFs, generate the figure PDFs into publication/figures using the documented command, then run python publication/reproduction/compile_documents.py OUTPUT_DIRECTORY with Tectonic. The table, bibliography and document-reference check runs offline. The publication archive includes the rendered documents and figures. Use the original Phase 10A review archive for full trial histories.
