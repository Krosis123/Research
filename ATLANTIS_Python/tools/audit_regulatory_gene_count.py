"""Count distinct rule-bearing K-12 loci in the published iMC1010v1 table."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re


SOURCE = "https://systemsbiology.ucsd.edu/sites/systemsbiology.ucsd.edu/files/Attachments/Images/downloads/Ecoli_core/iMC1010v1.xls"
FINGERPRINT = "5fda62b33b0a323fd094940558158a61ffec382f08497ee5b247f28870a661ff"


def audit(path):
    import xlrd

    content = path.read_bytes()
    digest = sha256(content).hexdigest()
    if digest != FINGERPRINT:
        raise ValueError("Expected the fingerprinted author-distributed iMC1010v1 workbook")
    workbook = xlrd.open_workbook(file_contents=content, on_demand=True)
    try:
        sheet = workbook.sheet_by_name("Regulation List")
        if sheet.row_values(0)[:3] != ["bNum", "Gene", "Rule"]:
            raise ValueError("Unrecognized gene and Boolean rule columns")
        genes, targets = set(), set()
        for i in range(1, sheet.nrows):
            locus, _, rule = (str(value).strip() for value in sheet.row_values(i)[:3])
            if not re.fullmatch(r"b\d{4}", locus) or locus in genes:
                raise ValueError(f"Noncanonical or duplicate K-12 locus in row {i+1}")
            genes.add(locus)
            if rule:
                targets.add(locus)
        return dict(source=SOURCE, sha256=digest, size_bytes=len(content), reader=xlrd.__version__,
                    source_sheet="Regulation List", source_range=f"A1:C{sheet.nrows}",
                    distinct_loci=len(genes), distinct_loci_with_explicit_rule=len(targets),
                    distinct_loci_without_rule=len(genes-targets),
                    canonical_target_id_sha256=sha256("\n".join(sorted(targets)).encode("ascii")).hexdigest())
    finally:
        workbook.release_resources()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(audit(args.workbook), indent=2)+"\n", encoding="utf-8")
