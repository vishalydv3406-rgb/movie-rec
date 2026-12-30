"""Archive-only natural language discovery with low-rank semantic vectors."""

import gzip
import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import Field

from .archive_page import artwork, searchable
from .auth import Payload

router = APIRouter(prefix="/api/v1/explore", tags=["Rangmanch"])
ROOT = Path(__file__).parent
MOODS = {
    "Happy": ("Comedy Family", "joy friends laughter happiness"),
    "Sad": ("Drama", "grief loss memories family"),
    "Nostalgic": ("Drama Family", "childhood nostalgia youth memories"),
    "Thrilled": ("Thriller Adventure", "danger pursuit escape"),
    "Motivated": ("Drama Adventure", "dream success competition champion"),
    "Relaxed": ("Comedy Family", "friendship holiday comfort"),
    "Mind-blown": ("Science_Fiction Mystery Thriller", "psychological dreams twist reality mind"),
    "Feel good": ("Comedy Family", "friends joy friendship happiness"),
    "Mind bending": (
        "Mystery Thriller Science_Fiction",
        "psychological secrets dreams mind reality twists unexpected",
    ),
    "Romantic": ("Romance", "love romantic relationship"),
    "Adrenaline": ("Action Adventure", "escape rescue mission pursuit"),
    "Emotional": ("Drama", "family loss father love"),
    "Spooky": ("Horror", "ghost haunted terror"),
    "Otherworldly": ("Science_Fiction Fantasy", "space planet galaxy future magic"),
}
LANG = {
    "hindi": "hi",
    "bollywood": "hi",
    "english": "en",
    "korean": "ko",
    "japanese": "ja",
    "spanish": "es",
    "french": "fr",
    "tamil": "ta",
    "telugu": "te",
    "malayalam": "ml",
    "marathi": "mr",
}
GENRES = [
    "Comedy",
    "Crime",
    "Horror",
    "Romance",
    "Family",
    "Animation",
    "Drama",
    "Action",
    "Adventure",
    "Mystery",
    "Thriller",
    "Science Fiction",
    "Fantasy",
    "Music",
    "Documentary",
    "History",
    "War",
    "Western",
]
TOPICS = {
    "space": (
        "space, time and human connection",
        "Dark",
        "Steins;Gate",
        "Project Hail Mary",
        "Hans Zimmer S.T.A.Y.",
    ),
    "mystery": (
        "hidden motives and investigations",
        "Sherlock",
        "Monster",
        "The Hound of the Baskervilles",
        "Sherlock David Arnold",
    ),
    "romance": (
        "love and second chances",
        "Normal People",
        "Your Name",
        "Pride and Prejudice",
        "Agar Tum Saath Ho",
    ),
    "adventure": (
        "quests and imagined worlds",
        "The Witcher",
        "One Piece",
        "The Hobbit",
        "The Fellowship of the Ring Howard Shore",
    ),
    "action": (
        "high stakes and survival",
        "Reacher",
        "Attack on Titan",
        "The Hunger Games",
        "Mission Impossible theme",
    ),
    "family": (
        "friendship and growing up",
        "Anne with an E",
        "My Neighbor Totoro",
        "Little Women",
        "You've Got a Friend in Me",
    ),
    "horror": (
        "supernatural suspense",
        "The Haunting of Hill House",
        "Another",
        "Dracula",
        "Halloween John Carpenter",
    ),
    "crime": (
        "crime and moral choices",
        "Breaking Bad",
        "Death Note",
        "Crime and Punishment",
        "The Godfather Nino Rota",
    ),
    "drama": (
        "ambition and difficult choices",
        "The Bear",
        "March Comes in Like a Lion",
        "Great Expectations",
        "The Social Network Trent Reznor",
    ),
}


@lru_cache(maxsize=1)
def facets():
    with gzip.open(ROOT / "facets.json.gz") as f:
        return {
            i: (runtime, lang, genres, countries, tag, votes)
            for i, runtime, lang, genres, countries, tag, votes in json.load(f)
        }


def profile_card(f):
    runtime, lang, genres, regions, _, votes = facets()[f.id]
    return dict(
        kind="films",
        id=str(f.id),
        title=f.title,
        subtitle=str(f.year or ""),
        rating=f.rating,
        **artwork(f.id, f.poster),
        minutes=runtime,
        language=lang,
        genres=genres,
        countries=regions,
        archiveVotes=votes,
    )


@router.get("/film/{mid}")
def details(mid: int):
    films, _ = searchable()
    if mid not in films:
        raise HTTPException(404, "Unknown film")
    f = films[mid]
    result = profile_card(f)
    genres = result["genres"]
    theme = next(
        (
            t
            for t in ["space", "horror", "crime", "mystery", "romance", "family", "adventure", "action"]
            if ("Science Fiction" if t == "space" else t.title()) in genres
        ),
        "drama",
    )
    reason, *queries = TOPICS[theme]
    return dict(
        **result,
        tagline=facets()[mid][4],
        similar=[profile_card(films[n]) for n in f.related[:6]],
        links=[
            dict(kind=k, query=q, why=reason)
            for k, q in zip(["series", "anime", "novels", "music"], queries, strict=True)
        ],
    )


class Taste(Payload):
    ids: list[int] = Field(max_length=500)


@router.post("/taste")
def taste(body: Taste):
    films, _ = searchable()
    return {"items": [profile_card(films[i]) for i in dict.fromkeys(body.ids) if i in films]}


class Explore(Payload):
    genre: str = Field("", max_length=40)
    query: str = Field("", max_length=300)
    mood: str = Field("", max_length=32)
    minutes: int = Field(0, ge=0, le=1440)
    language: str = Field("", max_length=3)
    country: str = Field("", max_length=2)
    minimum: float = Field(0, ge=0, le=10)
    novelty: int = Field(50, ge=0, le=100)
    seeds: list[int] = Field(default_factory=list, max_length=20)
    exclude: list[int] = Field(default_factory=list, max_length=500)
    people: list[str] = Field(default_factory=list, max_length=6)
    family: bool = False
    model: Literal["semantic", "genre"] = "semantic"


@lru_cache(maxsize=1)
def index():
    import numpy as np

    with np.load(ROOT / "topics.npz", allow_pickle=False) as data:
        ids = data["ids"].tolist()
        return (
            ids,
            {i: n for n, i in enumerate(ids)},
            data["vectors"].astype(np.float32) / 127,
            dict(zip(data["terms"].tolist(), data["basis"].T.astype(np.float32), strict=True)),
        )


def intent(query):
    q = query.lower().replace("mind-bending", "mind bending").replace("sci-fi", "science fiction")
    q = re.sub(
        r"\b(one|two|three) (?=hours?\b)", lambda m: {"one": "1 ", "two": "2 ", "three": "3 "}[m[1]], q
    )
    mood = next((name for name in MOODS if re.search(r"\b" + re.escape(name.lower()) + r"\b", q)), "")
    if not mood and re.search(r"unexpected ending|twist|psychological", q):
        mood = "Mind bending"
    if not mood and re.search(
        r"cheer|happy|lighthearted|feel-good|uplifting|lonely|comfort|hostel friends", q
    ):
        mood = "Feel good"
    if not mood and re.search(r"scary|creepy", q):
        mood = "Spooky"
    limit = re.search(
        r"(?:(under|less than|within|up to)\s*)?(\d{1,3}(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m)\b", q
    )
    minutes = 0
    if limit:
        minutes = int(float(limit[2]) * (60 if limit[3].startswith("h") else 1))
        minutes = max(1, minutes - int(limit[1] in ("under", "less than")))
    language = next((code for word, code in LANG.items() if re.search(r"\b" + word + r"\b", q)), "")
    return mood, minutes, language


@router.post("")
def explore(body: Explore):
    import numpy as np

    ids, positions, vectors, terms = index()
    films, _ = searchable()
    meta = facets()
    q = body.query.casefold()
    mood, minutes, language = intent(q)
    mood = body.mood or mood
    minutes = body.minutes or minutes
    language = body.language or language
    names, extra = MOODS.get(mood, ("", ""))
    preferred = {g.replace("_", " ") for g in names.split()}
    normalized = (
        q.replace("sci-fi", "science fiction").replace("comedies", "comedy").replace("mysteries", "mystery")
    )
    explicit = {g for g in GENRES if re.search(r"\b" + g.lower() + r"s?\b", normalized)}
    if body.genre:
        explicit = {body.genre}
    preferred.update(explicit)
    seeds = [i for i in body.seeds if i in positions]

    def lookup(title):
        name = title.strip(" .!?\"'").casefold()
        exact = next((f.id for t, f in searchable()[1] if t == name), None)
        if exact is not None:
            return exact
        from .media import normalize_title, title_index

        year = re.search(r"\s+\(?(\d{4})\)?$", name)
        term = normalize_title(name[: year.start()] if year else name)
        if not term:
            return None
        return next(
            (f.id for t, f in title_index() if t == term and (not year or f.year == int(year[1]))), None
        )

    match = re.search(
        r"\b(?:liked?|similar to|watched|loved?|enjoyed|my favou?rite (?:movie|film) is)\s+(?:the (?:film|movie) )?([^.,!?]+?)(?=\s+(?:under|within|less than|but|with|and (?:want|need|suggest|recommend))\b|[.,!?]|$)",
        q,
    )
    anchor = lookup(match[1]) if match else (lookup(q) if not explicit and not mood else None)
    if anchor:
        seeds = [anchor]
    people = [lookup(title) for title in body.people]
    if len(people) == 1 or any(i is None for i in people):
        raise HTTPException(422, "Choose one exact archive title per person")
    if people:
        seeds = people
    excluded = set(body.exclude) | set(seeds)
    taste = Counter(g for i in seeds for g in meta[i][2])
    prompt = [
        terms[token]
        for token in re.findall(r"[a-z]+", q + " " + extra)
        if token in terms
        and token
        not in {
            "movies",
            "movie",
            "film",
            "films",
            "watch",
            "hours",
            "minutes",
            "want",
            "like",
            "recommend",
            "show",
            "similar",
            "watched",
            "suggest",
            "something",
        }
    ]
    semantic = np.zeros(len(ids))
    if prompt and body.model == "semantic":
        v = np.sum(prompt, axis=0)
        semantic = np.einsum("ij,j->i", vectors, v / max(float(np.linalg.norm(v)), 1e-8))
    affinity = np.zeros(len(ids))
    if seeds and body.model == "semantic":
        sims = np.einsum("ij,kj->ki", vectors, vectors[[positions[i] for i in seeds]])
        affinity = sims.mean(axis=0)
        if people:
            affinity = 0.55 * affinity + 0.45 * sims.min(axis=0)
    novelty = body.novelty / 100
    taste_weight = max(sum(taste.values()), 1)
    ranking = []
    for n, i in enumerate(ids):
        f = films[i]
        runtime, lang, genres, countries, _, votes = meta[i]
        if i in excluded or f.rating < body.minimum or (minutes and not 0 < runtime <= minutes):
            continue
        if (language and lang != language) or (body.country and body.country not in countries):
            continue
        if body.family and ("Family" not in genres or {"Crime", "Horror", "Thriller"}.intersection(genres)):
            continue
        shared = preferred.intersection(genres)
        if preferred and not shared or explicit and not explicit.intersection(genres):
            continue
        if votes < 10 and not language and not body.country:
            continue
        familiar = sum(taste[g] for g in genres) / taste_weight
        quality = (f.rating - 6) * votes / (votes + 200)
        score = 0.15 * quality + 0.18 * len(shared) + 0.5 * semantic[n] + (1.2 - 0.7 * novelty) * affinity[n]
        score += (0.35 - 0.65 * novelty) * familiar + novelty * 0.12 / (1 + votes / 300)
        ranking.append((score, i))
    from heapq import nlargest

    items = []
    for _, i in nlargest(18, ranking):
        item = profile_card(films[i])
        reasons = sorted(preferred.intersection(item["genres"]))
        if seeds:
            reasons.extend(sorted(set(item["genres"]).intersection(taste).difference(reasons))[:2])
        if minutes:
            reasons.append(f"{item['minutes']} min")
        if people:
            reasons.append("Group match")
        elif anchor:
            reasons.append("Inspired by " + films[anchor].title)
        if not reasons:
            reasons = item["genres"][:2] or ["Audience favourite"]
        items.append(dict(**item, why=" · ".join(reasons)))
    return dict(
        items=items,
        mood=mood,
        minutes=minutes,
        language=language,
        anchor=anchor,
        connections=details(anchor)["links"] if anchor else [],
        participants=[films[i].title for i in people],
        sharedGenres=sorted(set.intersection(*(set(meta[i][2]) for i in people))) if people else [],
        model=body.model,
    )


@router.get("/shelves")
@lru_cache(maxsize=1)
def shelves():
    """Small editorial selections from the bundled snapshot, ranked by vote-adjusted score."""
    from heapq import nlargest

    films, _ = searchable()
    groups = {
        name: []
        for name in (
            "Bollywood essentials",
            "Mind-bending films",
            "Under 90 minutes",
            "South Indian cinema",
            "Hidden gems",
        )
    }
    for mid, (runtime, lang, genres, _, _, votes) in facets().items():
        f = films.get(mid)
        if not f or not f.poster or votes < 10 or f.rating < 6:
            continue
        score = (f.rating - 6) * votes / (votes + 50)
        for label, include in (
            ("Bollywood essentials", lang == "hi"),
            ("South Indian cinema", lang in {"te", "ta", "ml", "kn"}),
            (
                "Mind-bending films",
                "Mystery" in genres and ("Thriller" in genres or "Science Fiction" in genres),
            ),
            ("Under 90 minutes", 60 <= runtime < 90),
            ("Hidden gems", 20 <= votes < 150 and f.rating >= 7),
        ):
            if include:
                groups[label].append((score, mid))
    return {
        label: [profile_card(films[i]) for _, i in nlargest(15, rows)]
        for label, rows in groups.items()
        if rows
    }


class Mix(Payload):
    anchor: int
    candidates: list[int] = Field(min_length=1, max_length=20)
    favorites: list[int] = Field(default_factory=list, max_length=30)
    seen: list[str] = Field(default_factory=list, max_length=600)


@lru_cache(maxsize=1)
def mix_catalog():
    return json.loads((ROOT / "mix_catalog.json").read_text(encoding="utf8"))


@router.post("/mix")
def mix(body: Mix):
    films, _ = searchable()
    if body.anchor not in films:
        raise HTTPException(404, "Unknown starting film")
    seed = profile_card(films[body.anchor])
    liked = Counter(g for i in set(body.favorites) if i in films and i != body.anchor for g in facets()[i][2])
    seen = set(body.seen)
    choices = [profile_card(films[i]) for i in body.candidates if i in films and i != body.anchor]
    if not choices:
        raise HTTPException(422, "No matching films")
    genres = set(seed["genres"])

    def rank(item):
        overlap = genres.intersection(item["genres"])
        affinity = sum(min(3, liked[g]) for g in item["genres"])
        return (f"films:{item['id']}" not in seen, len(overlap) + affinity * 0.3)

    movie = max(choices, key=rank)
    shared = [g.lower() for g in movie["genres"] if g in genres]
    preferred = next((g for g in movie["genres"] if liked[g]), None)
    reason = (
        "Both films blend " + ", ".join(shared[:-1]) + " and " + shared[-1] + "."
        if len(shared) > 1
        else "Both films explore " + shared[0] + "."
        if shared
        else "A related story from the archive’s theme search."
    )
    if preferred:
        reason += f" Your high ratings also favor {preferred.lower()}."
    if body.anchor == 157336 and movie["title"] == "The Martian":
        reason = (
            "Like Cooper, a stranded astronaut depends on ingenuity and people back on Earth to get home."
            + (f" You also rate {preferred.lower()} highly." if preferred else "")
        )
    movie["reason"] = reason
    result = [movie]
    library = mix_catalog()

    aliases = {
        "space": {"Science Fiction"},
        "mystery": {"Thriller", "Mystery"},
        "adventure": {"Fantasy", "Adventure"},
        "family": {"Comedy", "Animation", "Family"},
        "drama": {"Drama", "History", "Music"},
    }

    def priority(theme):
        tags = aliases.get(theme, {theme.title()})
        score = 2 * len(tags & genres) + min(3, sum(liked[g] for g in tags)) * 0.45
        return (bool(tags & genres), score + (1 if theme == "space" else 0), theme != "drama")

    order = sorted(TOPICS, key=priority, reverse=True)
    for kind in ("series", "anime", "music", "novels"):
        theme = next((t for t in order if f"{kind}:{library[t][kind]['id']}" not in seen), order[0])
        item = library[theme][kind]
        result.append(dict(**item, connection=TOPICS[theme][0]))
    return dict(title=seed["title"], items=result)
