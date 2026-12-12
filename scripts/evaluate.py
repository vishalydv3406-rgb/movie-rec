"""Offline comparison on the MovieLens latest-small archive. No interaction data is exported."""

import csv
import hashlib
import io
import json
from collections import defaultdict
from itertools import combinations
from math import log2
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from backend import ml
from backend.library import Settings


def split(source: Path, available: set[int]):
    events = defaultdict(list)
    with ZipFile(source) as archive:

        def rows(name):
            with archive.open(f"ml-latest-small/{name}.csv") as stream:
                yield from csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig"))

        links = {
            r["movieId"]: int(r["tmdbId"])
            for r in rows("links")
            if r["tmdbId"] and int(r["tmdbId"]) in available
        }
        for row in rows("ratings"):
            mid = links.get(row["movieId"])
            if mid:
                events[int(row["userId"])].append((int(row["timestamp"]), mid, float(row["rating"])))
    profiles = {}
    truth = {}
    for uid, history in events.items():
        history.sort()
        pivot = int(0.8 * len(history))
        if not pivot:
            continue
        profiles[uid] = {i: (r - 3) / 2 for _, i, r in history[:pivot]}
        relevant = {i for _, i, r in history[pivot:] if r >= 4} - profiles[uid].keys()
        if relevant:
            truth[uid] = relevant
    return set(links.values()), profiles, truth


def metrics(ids, truth, genres, k):
    hits = [rank for rank, i in enumerate(ids[:k], 1) if i in truth]
    p, r = len(hits) / k, len(hits) / len(truth)
    ideal = min(k, len(truth))
    ap = sum(n / rank for n, rank in enumerate(hits, 1)) / ideal
    dcg = sum(1 / log2(rank + 1) for rank in hits)
    idcg = sum(1 / log2(rank + 1) for rank in range(1, ideal + 1))
    distances = [
        1 - len(genres[i] & genres[j]) / len(genres[i] | genres[j])
        for i, j in combinations(ids[:k], 2)
        if genres[i] | genres[j]
    ]
    return [
        p,
        r,
        2 * p * r / (p + r) if hits else 0,
        ap,
        dcg / idcg,
        float(np.mean(distances)) if distances else 0,
    ]


def evaluate(source: Path, k=10):
    full = ml.ranker(ml.version())
    candidates, profiles, truth = split(source, set(full.ids))
    films = {i: f for i, f in full.films.items() if i in candidates}
    engine = ml.Ranker(films, full.features[[full.positions[i] for i in films]])
    genres = {i: set(f.genres) for i, f in films.items()}
    report = dict(
        dataset=source.name,
        sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        k=k,
        candidates=len(films),
        users=len(truth),
        training_profiles=len(profiles),
        training_ratings=sum(map(len, profiles.values())),
        holdout="Last 20% per user by timestamp then ID, relevant >= 4 stars, unseen only",
        settings="Close matches, no preference filters",
        models={},
    )
    for name, blend in dict(
        popularity=[0, 0, 1], content=[1, 0, 0], collaborative=[0, 1, 0], hybrid=ml.weights().tolist()
    ).items():
        scores = []
        seen = set()
        for uid, positive in truth.items():
            rows = engine.rank(profiles, uid, set(), Settings(mode="Close matches"), k, blend)
            ids = [row["tmdb_id"] for row in rows]
            seen.update(ids)
            scores.append(metrics(ids, positive, genres, k))
        fields = ["precision", "recall", "f1", "map", "ndcg", "genre_diversity"]
        report["models"][name] = dict(
            zip(fields, np.mean(scores, axis=0).round(6).tolist(), strict=True),
            coverage=round(len(seen) / len(films), 6),
            weights=blend,
        )
        print(name, report["models"][name], flush=True)
    return report


if __name__ == "__main__":
    output = Path("docs/evaluation.json")
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(evaluate(Path(".local/ml-latest-small.zip")), indent=2) + "\n")
