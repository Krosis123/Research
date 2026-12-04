"""Refresh publisher metadata and build the offline bibliography."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import html
import json
from pathlib import Path
from urllib.parse import quote
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
ARXIV = {"drobyshev":"2606.30270", "whitebox":"2303.11317", "rossini":"2408.08814",
         "montanaro":"1504.06987", "quest":"1802.08032", "vidal":"quant-ph/0301063",
         "bbht":"quant-ph/9605034", "markov":"quant-ph/0511069", "brassard":"quant-ph/0005055",
         "dubrova":"0901.4448"}
OPEN = {"atlantis":"https://www.nature.com/articles/s41598-018-22031-3",
        "mori":"https://pmc.ncbi.nlm.nih.gov/articles/PMC9157468/",
        "bbm":"https://www.biorxiv.org/content/10.1101/2023.06.12.544361v1"}
COMPLEXITY = {
    "grover":"Ideal unstructured search uses order sqrt(N) queries for one marked label.",
    "bbht":"Expected order sqrt(N/M) queries for an unknown positive marked count under its oracle assumptions.",
    "brassard":"Order 1/sqrt(a) coherent preparations and inverses in the ideal amplification model.",
    "akutsu":"For the stated nested-canalyzing bounded-treewidth setting, fixed-period polynomial with exponent depending on period and width.",
    "drobyshev":"For each fixed exact period k >= 2, polynomial time or NP-complete by closed local rule family.",
    "whitebox":"Linear oracle-simulation calls in the stated algorithm; contraction time is an additional cost.",
    "markov":"Polynomial circuit size factor times exponential in the relevant contraction-width parameter.",
    "vidal":"Polynomial in circuit size and maximal maintained Schmidt rank under its simulation assumptions.",
    "bennett":"Parameterized reversible time-space trade-offs; neither constant ancilla nor unchanged time in general.",
}
KEYS = "key doi topic inspected formulation method relevance".split()


def lookup(row):
    key, doi = row["key"], row["doi"]
    row["stable_url"] = "https://doi.org/" + quote(doi, safe="/")
    if key == "drobyshev":
        row.update(title="A Complete Complexity Dichotomy for Cyclic Attractor Detection in Boolean Networks with Restricted Local Rules",
                   authors=["Alexander Drobyshev", "Grigoriy Bokov"], date=[2026, 7, 8],
                   venue="arXiv (v2)", type="posted-content", doi_check="arXiv primary record")
    else:
        url = "https://api.crossref.org/works/" + quote(doi, safe="")
        try:
            with urlopen(url, timeout=25) as rsp:
                rec = json.load(rsp)["message"]
        except HTTPError as error:
            if error.code != 429:
                raise
            request = Request(row["stable_url"], headers={"Accept":"application/vnd.citationstyles.csl+json"})
            with urlopen(request, timeout=25) as rsp:
                rec = json.load(rsp)
            if isinstance(rec.get("title"), str):
                rec["title"] = [rec["title"]]
            if isinstance(rec.get("container-title"), str):
                rec["container-title"] = [rec["container-title"]]
        if rec["DOI"].casefold() != doi.casefold():
            raise ValueError(doi)
        row.update(title=html.unescape(rec["title"][0]).strip(),
                   authors=[" ".join(a[name] for name in ("given","family") if a.get(name))
                            for a in rec.get("author", [])],
                   date=(rec.get("published") or rec["issued"])["date-parts"][0],
                   venue=(rec.get("container-title") or ["bioRxiv"])[0], type=rec["type"],
                   volume=rec.get("volume"), issue=rec.get("issue"),
                   pages=rec.get("page") or rec.get("article-number"), doi_check="Crossref verified")
    row["peer_review"] = ("preprint" if key in {"drobyshev","bbm"} else
                          "published conference proceedings" if row["type"] == "proceedings-article"
                          else "published scholarly venue")
    row["open_full_text"] = (f"https://arxiv.org/abs/{ARXIV[key]}" if key in ARXIV else OPEN.get(key))
    row["research_problem"] = row["topic"]
    row["principal_result"] = row["formulation"]
    row["experimental_methodology"] = row["method"]
    row["novelty_boundary"] = row["relevance"]
    row["full_text_availability"] = "open-copy pointer recorded" if row["open_full_text"] else "no open copy identified in this pass"
    row["complexity"] = COMPLEXITY.get(key, "No quantitative bound extracted in this pass.")
    return row


def escape(value):
    return str(value).replace(chr(8201), " ").replace("&", r"\&").replace("_", r"\_").replace("%", r"\%")


def bibliography(records):
    entries = []
    for row in records:
        kind = ("misc" if row["peer_review"] == "preprint" else
                "inproceedings" if row["type"] == "proceedings-article" else "article")
        fields = {"title":"{" + escape(row["title"]) + "}", "author":" and ".join(escape(a) for a in row["authors"]),
                  ("booktitle" if kind=="inproceedings" else "journal" if kind=="article" else "howpublished"):escape(row["venue"]),
                  "year":row["date"][0], "doi":row["doi"], "url":row["stable_url"],
                  **{k:row.get(k) for k in ("volume","pages")}, "number":row.get("issue")}
        content = ",\n".join(f"  {key} = {{{value}}}" for key,value in fields.items() if value)
        entries.append(f"@{kind}{{{row['key']},\n{content}\n}}")
    return "\n\n".join(entries) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    path = ROOT/"literature/index.json"
    if args.refresh:
        raw = (ROOT/"literature/sources.psv").read_text(encoding="utf-8").splitlines()
        rows = [dict(zip(KEYS,line.split("|"),strict=True)) for line in raw if line.strip()]
        with ThreadPoolExecutor(max_workers=2) as pool:
            records = list(pool.map(lookup, rows))
        path.write_text(json.dumps(records,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    records = json.loads(path.read_text(encoding="utf-8"))
    cited = ROOT/"bibliography/references.bib"
    content = bibliography(records)
    if args.refresh:
        cited.write_text(content, encoding="utf-8")
    else:
        assert cited.read_text(encoding="utf-8") == content


if __name__ == "__main__":
    main()
