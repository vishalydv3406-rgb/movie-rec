"""Sparse TF-IDF index, neighbor voting and personalized reranking."""

import os
from collections import Counter, defaultdict
from functools import lru_cache
from math import sqrt
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from dotenv import load_dotenv
from scipy.sparse import csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize
from sqlalchemy import select
from sqlalchemy.orm import Session

from catalog import load_catalog
from taste import DISCOVERY, decade

from .db import History, Preference, Rating

load_dotenv()
MODEL_DIR = Path(os.getenv("MODEL_DIR", ".local/models"))
INDEX = MODEL_DIR / "content-v1.npz"


@lru_cache(maxsize=1)
def catalog():
    return load_catalog()


def fit(films):
    # Word bigrams capture recurring plot keywords in the absence of a keywords column.
    texts = [f"{f.title} {f.overview} {f.tagline} {' '.join(f.genres)} {f.language}" for f in films]
    if not texts:
        return csr_matrix((0, 0))
    vectorizer = TfidfVectorizer(
        max_features=50000, ngram_range=(1, 2), stop_words="english", sublinear_tf=True, dtype=np.float32
    )
    try:
        return vectorizer.fit_transform(texts)
    except ValueError as error:
        if "empty vocabulary" not in str(error):
            raise
        return csr_matrix((len(texts), 1), dtype=np.float32)


def train():
    films = catalog()
    matrix = fit(films.values())
    MODEL_DIR.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(dir=MODEL_DIR, delete=False) as out:
        np.savez(
            out,
            ids=list(films),
            data=matrix.data,
            indices=matrix.indices,
            indptr=matrix.indptr,
            shape=matrix.shape,
        )
    os.replace(out.name, INDEX)
    return matrix.shape[0]


@lru_cache(maxsize=1)
def index(version: int):
    films = catalog()
    if version:
        with np.load(INDEX, allow_pickle=False) as data:
            if data["ids"].tolist() == list(films):
                return csr_matrix((data["data"], data["indices"], data["indptr"]), shape=tuple(data["shape"]))
    return fit(films.values())


def version():
    return INDEX.stat().st_mtime_ns if INDEX.exists() else 0


def matrix():
    return index(version())


def signals(db: Session, uid: int):
    """Only opted-in neighbors contribute. No peer identity leaves the service."""
    profiles = defaultdict(dict)
    peers = select(Preference.user_id).where(Preference.contribute.is_(True))
    for table in (History, Rating):
        for row in db.scalars(select(table).where((table.user_id == uid) | table.user_id.in_(peers))):
            score = 0
            if isinstance(row, History):
                if row.watched_at:
                    score = 0.25
            elif row.reaction == "pass":
                score = -1
            elif row.favourite or row.reaction == "love":
                score = 1
            elif row.score:
                score = (row.score - 3) / 2
            if score:
                profiles[row.user_id][row.movie_id] = score
    return profiles


def neighbors(profiles, uid):
    target = profiles.get(uid, {})
    norm = sqrt(sum(v * v for v in target.values()))
    if not norm:
        return {}
    near = []
    for other, items in profiles.items():
        if other == uid or not items:
            continue
        dot = sum(v * target.get(i, 0) for i, v in items.items())
        if dot > 0:
            near.append((dot / (norm * sqrt(sum(v * v for v in items.values()))), other))
    totals = Counter()
    weights = 0
    for sim, other in sorted(near, reverse=True)[:30]:
        weights += sim
        for i, v in profiles[other].items():
            totals[i] += v * sim
    return {i: v / weights for i, v in totals.items()} if weights else {}


def weights():
    values = np.array(
        [
            float(os.getenv(k, d))
            for k, d in (("CONTENT_WEIGHT", 0.55), ("COLLAB_WEIGHT", 0.30), ("POPULARITY_WEIGHT", 0.15))
        ]
    )
    if not np.all(np.isfinite(values)) or values.min() < 0 or not values.sum():
        raise ValueError("Recommendation weights must be finite, nonnegative and have a positive sum")
    return values / values.sum()


class Ranker:
    def __init__(self, films, features):
        self.films = films
        self.ids = list(films)
        self.positions = {i: n for n, i in enumerate(films)}
        self.features = features
        self.popularity = np.asarray([max(0, (f.rank - 5) / 4) for f in films.values()])

    def similarity(self, profile):
        rows = [(self.positions[i], v) for i, v in profile.items() if i in self.positions and v]
        if not rows:
            return np.zeros(len(self.ids))
        positions, values = zip(*rows, strict=True)
        vector = normalize(csr_matrix([values]) @ self.features[list(positions)])
        return (self.features @ vector.T).toarray().ravel()

    def rank(self, profiles, uid, excluded, settings, limit=10, blend=None):
        profile = profiles.get(uid, {})
        peers = neighbors(profiles, uid)
        content = self.similarity(profile)
        alpha, beta, gamma = weights() if blend is None else blend
        scores = alpha * content + gamma * self.popularity
        for i, value in peers.items():
            if i in self.positions:
                scores[self.positions[i]] += beta * value
        preferred = set(settings.genres or [])
        liked = [self.films[i] for i, v in profile.items() if v > 0 and i in self.films]
        genres = {g for f in liked for g in f.genres}
        decades = {decade(f) for f in liked}
        languages = {f.language for f in liked}
        explore = DISCOVERY[settings.mode] if liked else 0
        eligible = []
        for n, i in enumerate(self.ids):
            f = self.films[i]
            if i in excluded or i in profile or f.rating < settings.min_rating:
                continue
            if settings.max_minutes and not 0 < f.runtime <= settings.max_minutes:
                continue
            if settings.start_year and f.year < settings.start_year:
                continue
            if settings.end_year and not 0 < f.year <= settings.end_year:
                continue
            shared = preferred.intersection(f.genres)
            if preferred and not shared:
                continue
            novel = (
                bool(set(f.genres) - genres)
                + bool(f.language and f.language not in languages)
                + bool(f.year and decade(f) not in decades)
            )
            score = scores[n] + 0.02 * len(shared) + explore * (0.022 * novel + 0.02 / (1 + f.votes / 200))
            eligible.append((float(score), n))
        from heapq import nlargest

        result = []
        for score, n in nlargest(limit, eligible):
            film = self.films[self.ids[n]]
            reasons = []
            if content[n] > 0 and liked and alpha:
                anchors = [self.positions[f.id] for f in liked]
                sims = (self.features[anchors] @ self.features[n : n + 1].T).toarray().ravel()
                reasons.append(f"Similar story or metadata to {liked[int(sims.argmax())].title}")
            if beta and peers.get(film.id, 0) > 0:
                reasons.append("Favored by viewers with similar taste")
            if preferred:
                reasons.append("Matches " + ", ".join(sorted(preferred.intersection(film.genres))))
            if settings.max_minutes:
                reasons.append(f"Fits your {settings.max_minutes}-minute limit")
            if not reasons:
                reasons.append("Audience rating weighted by vote count")
            fresh = sorted(set(film.genres) - genres)
            if explore and fresh:
                reasons.append(f"Explore {fresh[0].lower()}")
            result.append({**film.card(), "score": round(score, 6), "why": reasons})
        return result


@lru_cache(maxsize=1)
def ranker(stamp):
    return Ranker(catalog(), index(stamp))


if __name__ == "__main__":
    print("Indexed films", train())
