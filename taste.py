"""Rank archive films from explicit preferences and explain the selected matches."""

from collections import Counter
from dataclasses import dataclass
from heapq import nlargest
from math import log1p

from catalog import Film

DISCOVERY = {"Close matches": 0.0, "Branch out": 0.5, "Adventurous": 1.0}
DEFAULT_MODE = "Branch out"


def decade(film):
    return film.year // 10 * 10 if film.year else None


@dataclass
class Preferences:
    genres: Counter
    languages: Counter
    decades: Counter

    @classmethod
    def from_films(cls, films):
        return cls(
            Counter(g for film in films for g in film.genres),
            Counter(film.language for film in films if film.language),
            Counter(decade(film) for film in films if film.year),
        )


@dataclass(frozen=True)
class Pick:
    film: Film
    connection: str
    discovery: str


def recommendations(catalog, ratings, mode=DEFAULT_MODE, excluded=(), limit=5):
    loved = [catalog[i] for i, value in ratings.items() if value == "love" and i in catalog]
    if not loved or limit <= 0:
        return []
    passed = [catalog[i] for i, value in ratings.items() if value == "pass" and i in catalog]
    likes = Preferences.from_films(loved)
    skips = Preferences.from_films(passed)
    genre_peak = max(likes.genres.values(), default=1)
    skip_peak = max(skips.genres.values(), default=1)
    blocked = set(ratings) | set(excluded)
    explore = DISCOVERY[mode]
    candidates = []
    for film in catalog.values():
        if film.id in blocked or film.votes < 20 or not film.genres:
            continue
        genre_fit = sum(likes.genres[g] for g in film.genres) / (genre_peak * len(film.genres))
        same_language = likes.languages[film.language] / len(loved)
        same_decade = likes.decades[decade(film)] / len(loved)
        if not (genre_fit or same_language or same_decade):
            continue
        fit = 0.72 * genre_fit + 0.16 * same_language + 0.12 * same_decade
        avoidance = sum(skips.genres[g] for g in film.genres) / (skip_peak * len(film.genres))
        new_genre = any(g not in likes.genres for g in film.genres)
        new_language = bool(film.language and film.language not in likes.languages)
        new_decade = bool(film.year and decade(film) not in likes.decades)
        rarity = max(0, 1 - log1p(film.votes) / log1p(4000))
        novelty = 0.32 * new_genre + 0.24 * new_language + 0.16 * new_decade + 0.28 * rarity
        quality = (film.rank - 6) / 3
        score = (1 - 0.52 * explore) * fit + 0.66 * explore * novelty + 0.35 * quality - 0.18 * avoidance
        candidates.append((score, film))

    # Penalize repeated genre combinations within a slate, especially at higher discovery settings.
    pool = nlargest(80, candidates, key=lambda row: (row[0], row[1].votes, -row[1].id))
    selected = []
    while pool and len(selected) < limit:
        index = max(range(len(pool)), key=lambda i: pool[i][0])
        _, choice = pool.pop(index)
        selected.append(explain(choice, loved, likes))
        chosen_genres = set(choice.genres)
        for i, (score, film) in enumerate(pool):
            overlap = len(chosen_genres.intersection(film.genres)) / len(chosen_genres.union(film.genres))
            pool[i] = (score - (0.03 + 0.09 * explore) * overlap, film)
    return selected


def explain(film, loved, likes):
    def overlap(seed):
        return (
            len(set(seed.genres).intersection(film.genres)),
            bool(seed.language and seed.language == film.language),
            bool(seed.year and decade(seed) == decade(film)),
        )

    anchor = max(loved, key=overlap)
    shared = [g for g in film.genres if g in anchor.genres]
    if shared:
        connection = f"Like {anchor.title}, it features {' and '.join(shared[:2]).lower()}."
    elif film.language and film.language == anchor.language:
        connection = f"It shares an original language with {anchor.title}."
    else:
        connection = f"It comes from the same decade as {anchor.title}."
    fresh = [g for g in film.genres if g not in likes.genres]
    if fresh:
        discovery = f"{fresh[0]} is new among your loved films."
    elif film.language and film.language not in likes.languages:
        discovery = "Its original language is new among your loved films."
    elif film.year and decade(film) not in likes.decades:
        discovery = f"The {decade(film)}s are a new decade for your loved list."
    else:
        discovery = f"{film.votes:,} audience votes in the archive."
    return Pick(film, connection, discovery)
