"""Compile the public film cards and nearest neighbours from the bundled snapshot."""

import gzip
import json
from pathlib import Path

import numpy as np

from backend import ml
from catalog import discover


def build():
    films = ml.catalog()
    ids = list(films)
    positions = {mid: i for i, mid in enumerate(ids)}
    # Use the same normalized content vectors as the recommendation API.
    features = ml.fit(films.values()).astype(np.float64)
    transposed = features.T.tocsr()
    neighbours = []
    for start in range(0, len(ids), 64):
        # Bounded batches avoid materializing a full 45k x 45k matrix.
        scores = (features[start : start + 64] @ transposed).toarray()
        for offset, row in enumerate(scores):
            row[start + offset] = 0
            best = np.argpartition(-row, 12)[:12]
            neighbours.append([ids[i] for i in best[np.argsort(-row[best])] if row[i] > 0])
    cards = [
        [f.id, f.title, f.year, f.rating, f.poster.rsplit("/", 1)[-1], neighbours[positions[f.id]]]
        for f in discover(films.values())
    ]
    data = encode(cards)
    output = Path(__file__).resolve().parents[1] / "backend" / "archive.json.gz"
    output.write_bytes(gzip.compress(data, compresslevel=6, mtime=0))
    print(len(cards), "films,", output.stat().st_size, "bytes")


def encode(cards):
    def compact(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()

    return compact([len(cards), cards[:12]]) + b"\n" + compact(cards)


if __name__ == "__main__":
    build()
