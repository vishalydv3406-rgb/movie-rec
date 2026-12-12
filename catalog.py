"""Search and pair films from the bundled TMDB metadata snapshot."""

import ast
import csv
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Film:
    id: int
    title: str
    year: int
    runtime: int
    rating: float
    votes: int
    genres: tuple[str, ...]
    language: str
    overview: str
    poster: str
    collection: int | None = None
    tagline: str = ""

    @property
    def rank(self):
        # Shrink small samples towards 6/10 using the weight of 200 votes.
        return (self.rating * self.votes + 6 * 200) / (self.votes + 200)

    def card(self):
        return dict(
            tmdb_id=self.id,
            title=self.title,
            poster_url=self.poster,
            release_date=str(self.year or ""),
            vote_average=self.rating,
            runtime=self.runtime,
            source="archive",
        )


@lru_cache(maxsize=4096)
def _genres(raw):
    try:
        values = ast.literal_eval(raw)
    except (ValueError, SyntaxError):
        return ()
    if not isinstance(values, list):
        return ()
    return tuple(g["name"] for g in values if isinstance(g, dict) and isinstance(g.get("name"), str))


def _number(value):
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return 0
    return parsed if math.isfinite(parsed) and parsed >= 0 else 0


def collection_id(raw: str) -> int | None:
    if raw:
        match = re.search(r"'id': (\d+)", raw)
        if match:
            return int(match.group(1))
    return None


ARCHIVE_FILE = Path(__file__).with_name("movies_metadata.csv")


def load_catalog(path=ARCHIVE_FILE):
    films = {}
    with open(path, encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            raw_id = row["id"] or ""
            title = (row["title"] or "").strip()
            if row["adult"] != "False" or not raw_id.isdecimal() or not title:
                continue
            movie_id = int(raw_id)
            if movie_id in films:
                continue
            poster = row["poster_path"] or ""
            url = f"https://image.tmdb.org/t/p/w500{poster}" if re.fullmatch(r"/[\w-]+\.jpg", poster) else ""
            year = (row["release_date"] or "")[:4]
            films[movie_id] = Film(
                movie_id,
                title,
                int(year) if year.isdecimal() else 0,
                int(_number(row["runtime"])),
                min(10, _number(row["vote_average"])),
                int(_number(row["vote_count"])),
                _genres(row["genres"]),
                row["original_language"] or "",
                row["overview"] or "",
                url,
                collection_id(row.get("belongs_to_collection")),
                row.get("tagline") or "",
            )
    return films


SORTS = {
    "Audience favorites": lambda f: (f.rank, f.votes),
    "Most rated": lambda f: (f.votes, f.rating),
    "Newest first": lambda f: (f.year, f.votes),
    "Shortest first": lambda f: (-(f.runtime or float("inf")), f.votes),
}


def discover(
    films, query="", genres=(), decade=None, min_rating=0, max_minutes=None, order="Audience favorites"
):
    term = query.strip().casefold()
    matches = [
        film
        for film in films
        if (not term or term in film.title.casefold())
        and all(genre in film.genres for genre in genres)
        and (decade is None or decade <= film.year < decade + 10)
        and film.rating >= min_rating
        and (max_minutes is None or 0 < film.runtime <= max_minutes)
    ]
    return sorted(
        matches, key=lambda f: (bool(term) and f.title.casefold() == term, SORTS[order](f)), reverse=True
    )


def pairings(first, films, budget, intermission, limit=4):
    remaining = budget - first.runtime - intermission
    candidates = []
    for film in films:
        if film.id == first.id or not first.runtime or not 0 < film.runtime <= remaining:
            continue
        shared = tuple(g for g in first.genres if g in film.genres)
        if not shared:
            continue
        overlap = len(shared) / len(set(first.genres) | set(film.genres))
        candidates.append((overlap, film, shared))
    candidates.sort(key=lambda match: (match[0], match[1].rank, match[1].votes), reverse=True)
    return [(film, shared) for _, film, shared in candidates[:limit]]
