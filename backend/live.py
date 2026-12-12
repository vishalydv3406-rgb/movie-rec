"""Compatibility routes for the existing live listings and details."""

import os
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import cache

router = APIRouter(tags=["movie listings"])
TMDB_BASE = "https://api.themoviedb.org/3"
TMDB_IMG_500 = "https://image.tmdb.org/t/p/w500"


class TMDBMovieCard(BaseModel):
    tmdb_id: int
    title: str
    poster_url: str | None = None
    release_date: str | None = None
    vote_average: float | None = None


class TMDBMovieDetails(BaseModel):
    tmdb_id: int
    title: str
    overview: str | None = None
    release_date: str | None = None
    poster_url: str | None = None
    backdrop_url: str | None = None
    genres: list[dict] = Field(default_factory=list)
    vote_average: float | None = None
    runtime: int | None = None
    tagline: str | None = None
    trailer_url: str | None = None
    cast: list[dict] = Field(default_factory=list)


class TFIDFRecItem(BaseModel):
    title: str
    score: float
    tmdb: TMDBMovieCard | None = None


class SearchBundleResponse(BaseModel):
    query: str
    movie_details: TMDBMovieDetails
    tfidf_recommendations: list[TFIDFRecItem]
    genre_recommendations: list[TMDBMovieCard]


# =========================
# UTILS
# =========================
def _norm_title(t: str) -> str:
    return str(t).strip().lower()


def make_img_url(path: str | None) -> str | None:
    if not path:
        return None
    return f"{TMDB_IMG_500}{path}"


async def tmdb_get(path: str, params: dict, refresh: bool = False) -> dict:
    key = os.getenv("TMDB_API_KEY")
    if not key or key.startswith("replace_with_"):
        raise HTTPException(503, "Live listings need a TMDB key")
    name = cache.key("tmdb", path, params)
    if not refresh:
        hit = await run_in_threadpool(cache.read, name)
        if hit is not None:
            return hit
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.get(TMDB_BASE + path, params={**params, "api_key": key})
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, dict):
                raise ValueError("Malformed feed")
            ttl = 300 if path.startswith("/search") else 3600 if path.split("/")[-1].isdigit() else 900
            await run_in_threadpool(cache.write, name, result, ttl)
            return result
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Movie service unavailable") from None


async def tmdb_cards_from_results(results: list[dict], limit: int = 20) -> list[TMDBMovieCard]:
    out: list[TMDBMovieCard] = []
    for m in (results or [])[:limit]:
        out.append(
            TMDBMovieCard(
                tmdb_id=int(m["id"]),
                title=m.get("title") or m.get("name") or "",
                poster_url=make_img_url(m.get("poster_path")),
                release_date=m.get("release_date"),
                vote_average=m.get("vote_average"),
            )
        )
    return out


async def tmdb_movie_details(movie_id: int) -> TMDBMovieDetails:
    data = await tmdb_get(
        f"/movie/{movie_id}",
        {"language": "en-US", "append_to_response": "credits,videos"},
    )
    videos = data.get("videos", {}).get("results", [])
    trailer = next(
        (
            video
            for video in videos
            if video.get("site") == "YouTube" and video.get("type") == "Trailer" and video.get("key")
        ),
        None,
    )
    cast = data.get("credits", {}).get("cast", [])[:8]
    return TMDBMovieDetails(
        tmdb_id=int(data["id"]),
        title=data.get("title") or "",
        overview=data.get("overview"),
        release_date=data.get("release_date"),
        poster_url=make_img_url(data.get("poster_path")),
        backdrop_url=make_img_url(data.get("backdrop_path")),
        genres=data.get("genres", []) or [],
        vote_average=data.get("vote_average"),
        runtime=data.get("runtime"),
        tagline=data.get("tagline"),
        trailer_url=f"https://www.youtube.com/watch?v={trailer['key']}" if trailer else None,
        cast=[{"name": person.get("name"), "character": person.get("character")} for person in cast],
    )


async def tmdb_search_movies(query: str, page: int = 1) -> dict[str, Any]:
    """
    Raw TMDB response for keyword search (MULTIPLE results).
    Streamlit will use this for suggestions and grid.
    """
    return await tmdb_get(
        "/search/movie",
        {
            "query": query,
            "include_adult": "false",
            "language": "en-US",
            "page": page,
        },
    )


async def tmdb_search_first(query: str) -> dict | None:
    data = await tmdb_search_movies(query=query, page=1)
    results = data.get("results", [])
    return results[0] if results else None


# =========================
# ---------- HOME FEED (TMDB) ----------
@router.get("/home", response_model=list[TMDBMovieCard])
async def home(
    category: str = Query("popular"),
    limit: int = Query(24, ge=1, le=50),
):
    """
    Home feed for Streamlit (posters).
    category:
      - trending (trending/movie/day)
      - popular, top_rated, upcoming, now_playing  (movie/{category})
    """
    try:
        if category == "trending":
            data = await tmdb_get("/trending/movie/day", {"language": "en-US"})
            return await tmdb_cards_from_results(data.get("results", []), limit=limit)

        if category not in {"popular", "top_rated", "upcoming", "now_playing"}:
            raise HTTPException(status_code=400, detail="Invalid category")

        data = await tmdb_get(f"/movie/{category}", {"language": "en-US", "page": 1})
        return await tmdb_cards_from_results(data.get("results", []), limit=limit)

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=500, detail="Feed unavailable") from None


# ---------- TMDB KEYWORD SEARCH (MULTIPLE RESULTS) ----------
@router.get("/tmdb/search")
async def tmdb_search(
    query: str = Query(..., min_length=1, max_length=160),
    page: int = Query(1, ge=1, le=10),
):
    """
    Returns RAW TMDB shape with 'results' list.
    Streamlit will use it for:
      - dropdown suggestions
      - grid results
    """
    return await tmdb_search_movies(query=query, page=page)


# ---------- MOVIE DETAILS (SAFE ROUTE) ----------
@router.get("/movie/id/{tmdb_id}", response_model=TMDBMovieDetails)
async def movie_details_route(tmdb_id: int):
    return await tmdb_movie_details(tmdb_id)


# ---------- GENRE RECOMMENDATIONS ----------
@router.get("/recommend/genre", response_model=list[TMDBMovieCard])
async def recommend_genre(
    tmdb_id: int = Query(...),
    limit: int = Query(18, ge=1, le=50),
):
    """
    Given a TMDB movie ID:
    - fetch details
    - pick first genre
    - discover movies in that genre (popular)
    """
    details = await tmdb_movie_details(tmdb_id)
    return await genre_cards(details, limit)


async def genre_cards(details: TMDBMovieDetails, limit: int):
    tmdb_id = details.tmdb_id
    if not details.genres:
        return []

    genre_id = details.genres[0]["id"]
    discover = await tmdb_get(
        "/discover/movie",
        {
            "with_genres": genre_id,
            "language": "en-US",
            "sort_by": "popularity.desc",
            "page": 1,
        },
    )
    cards = await tmdb_cards_from_results(discover.get("results", []), limit=limit)
    return [c for c in cards if c.tmdb_id != tmdb_id]
