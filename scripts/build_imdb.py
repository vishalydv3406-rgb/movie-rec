"""Make a compact archive ID lookup for on-demand trailer links."""

import csv
import gzip
import json
import re
from pathlib import Path


def build():
    root = Path(__file__).resolve().parents[1]
    mapping = {}
    with (root / "movies_metadata.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            imdb = row.get("imdb_id") or ""
            if row["adult"] == "False" and row["id"].isdecimal() and re.fullmatch(r"tt[0-9]{6,12}", imdb):
                mapping.setdefault(row["id"], imdb)
    (root / "backend/imdb.json.gz").write_bytes(gzip.compress(json.dumps(mapping).encode(), mtime=0))
    print(len(mapping), "IMDB IDs")


if __name__ == "__main__":
    build()
