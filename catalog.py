"""Local movie catalog and explainable recommendations. No network or pickle input."""

import ast
import csv
import math
import re
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

DATA_FILE = Path(__file__).with_name("movies_metadata.csv")
POSTER_BASE = "https://image.tmdb.org/t/p/w342"
POSTER_PATH = re.compile(r"/[A-Za-z0-9_-]+\.(?:jpe?g|png|webp)", re.IGNORECASE)
MODES = {
    "balanced": (0.72, 0.23),
    "story": (0.91, 0.04),
    "genre": (0.30, 0.65),
}


def normalize(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value.casefold())
    unaccented = "".join(c for c in folded if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", unaccented))


def valid_poster(path: str) -> str | None:
    return POSTER_BASE + path if POSTER_PATH.fullmatch(path) else None


def finite(value, default=0.0):
    try:
        number = float(value)
        return number if math.isfinite(number) else default
    except (ValueError, TypeError):
        return default


def genre_names(raw: str) -> tuple[str, ...]:
    if not raw or len(raw) > 4096:
        return ()
    try:
        parsed = ast.literal_eval(raw)
    except (SyntaxError, ValueError, TypeError, RecursionError):
        return ()
    if not isinstance(parsed, list):
        return ()
    return tuple(
        dict.fromkeys(
            str(item["name"]).strip()
            for item in parsed
            if isinstance(item, dict)
            and isinstance(item.get("name"), str)
            and item["name"].strip()
        )
    )


@dataclass(frozen=True, slots=True)
class Movie:
    id: int
    title: str
    original_title: str
    release_date: str
    year: int | None
    genres: tuple[str, ...]
    overview: str
    tagline: str
    language: str
    rating: float
    votes: int
    popularity: float
    runtime: int | None
    poster_url: str | None

    @property
    def label(self) -> str:
        return f"{self.title} ({self.year})" if self.year else self.title

    @property
    def weighted_rating(self) -> float:
        return (self.rating * self.votes + 6.0 * 50) / (self.votes + 50)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class Recommendation:
    movie: Movie
    score: float
    shared_genres: tuple[str, ...]
    shared_terms: tuple[str, ...]

    def to_dict(self) -> dict:
        return {
            "movie": self.movie.to_dict(),
            "score": round(self.score, 4),
            "shared_genres": self.shared_genres,
            "shared_terms": self.shared_terms,
        }


def read_movies(path: Path) -> list[Movie]:
    by_id: dict[int, Movie] = {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):

            def field(key, row=row):
                return (row.get(key) or "").strip()

            raw_id = field("id")
            title = field("title")
            if not re.fullmatch(r"[0-9]{1,12}", raw_id) or not title:
                continue
            if field("adult").casefold() in {"true", "1", "yes"}:
                continue
            movie_id = int(raw_id)
            if movie_id < 1:
                continue
            release = field("release_date")
            year = (
                int(release[:4])
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}", release)
                else None
            )
            runtime = int(finite(field("runtime")))
            movie = Movie(
                id=movie_id,
                title=title,
                original_title=field("original_title"),
                release_date=release,
                year=year,
                genres=genre_names(field("genres")),
                overview=field("overview"),
                tagline=field("tagline"),
                language=field("original_language").casefold(),
                rating=min(10, max(0, finite(field("vote_average")))),
                votes=max(0, int(finite(field("vote_count")))),
                popularity=max(0, finite(field("popularity"))),
                runtime=runtime if runtime > 0 else None,
                poster_url=valid_poster(field("poster_path")),
            )
            previous = by_id.get(movie_id)
            if previous is None or movie.votes > previous.votes:
                by_id[movie_id] = movie
    return list(by_id.values())


class Catalog:
    def __init__(self, movies: list[Movie]):
        if not movies:
            raise ValueError("The movie catalog is empty.")
        self.movies = tuple(movies)
        self.by_id = {m.id: m for m in movies}
        self.positions = {m.id: i for i, m in enumerate(movies)}
        self.genres = tuple(sorted({g for m in movies for g in m.genres}))
        self.languages = tuple(sorted({m.language for m in movies if m.language}))
        self._genre_sets = tuple(frozenset(m.genres) for m in movies)
        self._titles = tuple(
            (normalize(m.title), normalize(m.original_title)) for m in movies
        )
        self._terms = TfidfVectorizer(
            stop_words="english",
            strip_accents="unicode",
            max_features=35_000,
            sublinear_tf=True,
            ngram_range=(1, 2),
            dtype=np.float32,
        )
        corpus = [f"{m.overview} {m.tagline} {m.title}" for m in movies]
        # Real catalogs always have usable tokens, but keep the fixture/small-catalog path robust.
        try:
            self._vectors = self._terms.fit_transform(corpus)
        except ValueError as error:
            if "empty vocabulary" not in str(error):
                raise
            self._vectors = None
        self._words = (
            self._terms.get_feature_names_out() if self._vectors is not None else ()
        )

    @staticmethod
    def _genre_overlap(first: frozenset, second: frozenset) -> float:
        union = first | second
        return len(first & second) / len(union) if union else 0.0

    @staticmethod
    def _title_match(query: str, tokens: set[str], titles: tuple[str, str]) -> int:
        rank = 0
        for title in titles:
            if title == query:
                rank = max(rank, 4)
            elif title.startswith(query):
                rank = max(rank, 3)
            elif tokens.issubset(set(title.split())):
                rank = max(rank, 2)
            elif query in title:
                rank = max(rank, 1)
        return rank

    def search(
        self,
        query="",
        *,
        genres=(),
        year_from=None,
        year_to=None,
        min_rating=0.0,
        min_votes=0,
        language=None,
        sort="relevance",
        limit=24,
        offset=0,
    ) -> tuple[list[Movie], int]:
        cleaned = normalize(query)
        if query.strip() and not cleaned:
            return [], 0
        tokens = set(cleaned.split())
        required_genres = frozenset(genres)
        result = []
        for index, movie in enumerate(self.movies):
            if required_genres and not required_genres <= self._genre_sets[index]:
                continue
            if year_from is not None and (movie.year is None or movie.year < year_from):
                continue
            if year_to is not None and (movie.year is None or movie.year > year_to):
                continue
            if movie.rating < min_rating or movie.votes < min_votes:
                continue
            if language and movie.language != language:
                continue
            match = (
                self._title_match(cleaned, tokens, self._titles[index])
                if cleaned
                else 0
            )
            if cleaned and match == 0:
                continue
            if sort == "rating":
                key = (movie.weighted_rating, movie.votes)
            elif sort == "newest":
                key = (movie.year or 0, movie.votes)
            elif sort == "popular" or not cleaned:
                key = (movie.popularity, movie.votes)
            else:
                key = (match, movie.popularity, movie.votes)
            result.append((key, movie.id, movie))
        result.sort(key=lambda x: (x[0], -x[1]), reverse=True)
        return [x[2] for x in result[offset : offset + limit]], len(result)

    def recommend(
        self,
        movie_id: int,
        *,
        limit=12,
        mode="balanced",
        genres=(),
        year_from=None,
        year_to=None,
        language=None,
        min_votes=0,
    ) -> list[Recommendation]:
        index = self.positions[movie_id]
        source_genres = self._genre_sets[index]
        required_genres = frozenset(genres)
        text_w, genre_w = MODES[mode]
        text_scores = (
            (self._vectors @ self._vectors[index].T).toarray().ravel()
            if self._vectors is not None
            else None
        )
        candidates = []
        normalized_title = self._titles[index][0]
        for j, movie in enumerate(self.movies):
            if j == index or self._titles[j][0] == normalized_title:
                continue
            movie_genres = self._genre_sets[j]
            if required_genres and not required_genres <= movie_genres:
                continue
            if year_from is not None and (movie.year is None or movie.year < year_from):
                continue
            if year_to is not None and (movie.year is None or movie.year > year_to):
                continue
            if (language and movie.language != language) or movie.votes < min_votes:
                continue
            text = float(text_scores[j]) if text_scores is not None else 0.0
            genre = self._genre_overlap(source_genres, movie_genres)
            if text < 0.025 and not genre:
                continue
            score = text_w * text + genre_w * genre + 0.05 * movie.weighted_rating / 10
            candidates.append((score, j))
        candidates.sort(key=lambda pair: (-pair[0], self.movies[pair[1]].id))

        # De-emphasize repeated exact genre combinations in balanced mode.
        selected = []
        seen = Counter()
        pool = candidates[: max(limit * 6, 48)]
        while pool and len(selected) < limit:
            i = max(
                range(len(pool)),
                key=lambda n: (
                    pool[n][0]
                    - (
                        0.018 * min(3, seen[self._genre_sets[pool[n][1]]])
                        if mode == "balanced"
                        else 0
                    )
                ),
            )
            score, j = pool.pop(i)
            movie = self.movies[j]
            seen[self._genre_sets[j]] += 1
            terms = ()
            if self._vectors is not None:
                overlap = self._vectors[index].multiply(self._vectors[j]).tocoo()
                top = sorted(zip(overlap.data, overlap.col), reverse=True)[:3]
                terms = tuple(str(self._words[k]) for _, k in top)
            selected.append(
                Recommendation(
                    movie,
                    score,
                    tuple(sorted(source_genres & self._genre_sets[j])),
                    terms,
                )
            )
        return selected


@lru_cache(maxsize=2)
def get_catalog(path: Path = DATA_FILE) -> Catalog:
    return Catalog(read_movies(path))
