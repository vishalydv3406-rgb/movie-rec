"""Recommendation endpoints and compatibility responses."""

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from . import cache, live, monitor
from .db import History, Preference, Rating, RecommendationLog, User, Watchlist
from .library import DB, Limit, Owner

router = APIRouter(tags=["recommendations"])


def similar_rows(movie_id: int, limit: int) -> list:
    import numpy as np

    from . import ml

    stamp = ml.version()
    name = cache.key("similar", stamp, movie_id, limit)
    hit = cache.read(name)
    if hit is not None:
        return hit
    engine = ml.ranker(stamp)
    if movie_id not in engine.positions:
        raise HTTPException(404, "Film missing from archive")
    scores = engine.similarity({movie_id: 1})
    scores[engine.positions[movie_id]] = -1
    rows = [
        {
            **engine.films[engine.ids[n]].card(),
            "score": float(scores[n]),
            "why": ["Similar plot, title or genres"],
        }
        for n in np.argsort(-scores)[:limit]
        if scores[n] > 0
    ]
    cache.write(name, rows, 3600)
    return rows


@router.get("/api/v1/recommendations/similar/{movie_id}")
def similar(movie_id: int, limit: Limit = 10) -> dict:
    return {"items": similar_rows(movie_id, limit)}


@router.get("/recommend/tfidf")
def tfidf(title: str = Query(min_length=1, max_length=180), top_n: int = Query(10, ge=1, le=50)) -> list:
    from . import ml

    match = max(
        (f for f in ml.catalog().values() if f.title.casefold() == title.strip().casefold()),
        key=lambda f: f.votes,
        default=None,
    )
    if not match:
        raise HTTPException(404, "Unknown archive title")
    return [{"title": r["title"], "score": r["score"]} for r in similar_rows(match.id, top_n)]


@router.get("/movie/search", response_model=live.SearchBundleResponse)
async def bundle(
    query: str = Query(min_length=1, max_length=160),
    tfidf_top_n: int = Query(12, ge=1, le=30),
    genre_limit: int = Query(12, ge=1, le=30),
):
    hit = await live.tmdb_search_first(query)
    if not hit:
        raise HTTPException(404, "No movie found")
    mid = int(hit["id"])
    details = await live.tmdb_movie_details(mid)
    try:
        matches = await run_in_threadpool(similar_rows, mid, tfidf_top_n)
    except HTTPException:
        matches = []
    return {
        "query": query,
        "movie_details": details,
        "tfidf_recommendations": [{"title": m["title"], "score": m["score"], "tmdb": m} for m in matches],
        "genre_recommendations": await live.genre_cards(details, genre_limit),
    }


@router.get("/api/v1/recommendations/trending")
async def trending(genre: str | None = None, limit: int = Query(12, ge=1, le=20)) -> dict:
    data = await live.tmdb_get("/trending/movie/day", {"language": "en-US"})
    matches = data.get("results", [])
    if genre:
        genres = await live.tmdb_get("/genre/movie/list", {"language": "en-US"})
        wanted = {g["id"] for g in genres.get("genres", []) if g["name"] == genre}
        matches = [m for m in matches if wanted.intersection(m.get("genre_ids", []))]
    return {"items": await live.tmdb_cards_from_results(matches, limit)}


def generate(db, user, limit):
    from . import ml

    peers = db.execute(
        select(User.id, User.revision)
        .join(Preference)
        .where(Preference.contribute.is_(True))
        .order_by(User.id)
    )
    name = cache.key(
        "personal",
        user.id,
        user.revision,
        limit,
        ml.version(),
        ml.weights().tolist(),
        [tuple(row) for row in peers],
    )
    result = cache.read(name)
    if result is None:
        with monitor.generation.time():
            result = compute(db, user, limit)
        cache.write(name, result, 300)
    return result


def compute(db, user, limit):
    from . import ml

    excluded = set()
    for table in (Rating, Watchlist, History):
        stmt = select(table.movie_id).where(table.user_id == user.id)
        if table is History:
            stmt = stmt.where(History.watched_at.is_not(None))
        if table is Rating:
            stmt = stmt.where(Rating.score.is_not(None) | Rating.reaction.is_not(None) | Rating.favourite)
        excluded.update(db.scalars(stmt))
    return ml.ranker(ml.version()).rank(
        ml.signals(db, user.id), user.id, excluded, db.get(Preference, user.id), limit
    )


@router.get("/api/v1/recommendations/personalized")
def personalized(db: DB, user: Owner, limit: Limit = 10) -> dict:
    items = generate(db, user, limit)
    db.add(RecommendationLog(user_id=user.id, movie_ids=[m["tmdb_id"] for m in items]))
    db.commit()
    return {"items": items}
