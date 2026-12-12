"""Train a compact latent semantic index for CPU-only discovery queries."""

import csv
import gzip
import json
import re
from pathlib import Path

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize
from threadpoolctl import threadpool_limits

from catalog import ARCHIVE_FILE, load_catalog


def build():
    root = Path(__file__).resolve().parents[1] / "backend"
    films = load_catalog()
    regions = {}
    with ARCHIVE_FILE.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["id"].isdecimal():
                regions.setdefault(
                    int(row["id"]),
                    re.findall(r"'iso_3166_1': '([A-Z]{2})'", row.get("production_countries") or ""),
                )
    rows = [
        [i, f.runtime, f.language, f.genres, regions.get(i, []), f.tagline[:160], f.votes]
        for i, f in films.items()
    ]
    (root / "facets.json.gz").write_bytes(
        gzip.compress(json.dumps(rows, ensure_ascii=False).encode(), mtime=0)
    )
    docs = [f"{f.title} {f.tagline} {f.overview} {' '.join(f.genres)}" for f in films.values()]
    words = TfidfVectorizer(
        max_features=16000, min_df=3, stop_words="english", sublinear_tf=True, dtype=np.float32
    )
    matrix = words.fit_transform(docs)
    model = TruncatedSVD(96, n_iter=6, random_state=42)
    with threadpool_limits(limits=2):
        features = normalize(model.fit_transform(matrix))
    np.savez_compressed(
        root / "topics.npz",
        ids=list(films),
        vectors=np.rint(features * 127).astype(np.int8),
        terms=words.get_feature_names_out().astype(str),
        basis=(model.components_ * words.idf_).astype(np.float16),
    )
    print(features.shape)


if __name__ == "__main__":
    build()
