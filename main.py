"""FastAPI entry point. The local catalog does not require a TMDB key."""

import os
import re
from typing import Annotated, Literal

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query

from catalog import Movie, get_catalog, valid_poster

load_dotenv()
app = FastAPI(
    title="Movie Rec API",
    version="4.0.0",
    description="Search a local movie catalog and get explainable recommendations.",
)
Mode = Literal["balanced", "story", "genre"]
Sort = Literal["relevance", "popular", "rating", "newest"]
TMDB_BASE = "https://api.themoviedb.org/3"


def _catalog():
    try:
        return get_catalog()
    except (OSError, ValueError) as error:
        raise HTTPException(
            503, "The local movie catalog could not be loaded."
        ) from error


def _movie(movie_id: int) -> Movie:
    movie = _catalog().by_id.get(movie_id)
    if movie is None:
        raise HTTPException(404, "Movie not found in the local catalog.")
    return movie


def _year_range(year_from, year_to):
    if year_from is not None and year_to is not None and year_from > year_to:
        raise HTTPException(422, "year_from must not be later than year_to.")


def _tmdb_enabled() -> bool:
    return bool(os.getenv("TMDB_API_KEY", "").strip())


async def _tmdb(path: str, **params):
    key = os.getenv("TMDB_API_KEY", "").strip()
    if not key:
        raise HTTPException(503, "Set TMDB_API_KEY to enable live TMDB data.")
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.get(
                f"{TMDB_BASE}{path}", params={"api_key": key, **params}
            )
        if response.status_code == 404:
            raise HTTPException(404, "Movie not found on TMDB.")
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as error:
        # Do not echo exceptions or upstream URLs, which may contain the API key.
        raise HTTPException(502, "TMDB is temporarily unavailable.") from error


def _local_card(movie: Movie) -> dict:
    return {
        "tmdb_id": movie.id,
        "title": movie.title,
        "poster_url": movie.poster_url,
        "release_date": movie.release_date,
        "vote_average": movie.rating,
    }


def _tmdb_card(movie: dict) -> dict:
    return {
        "tmdb_id": movie["id"],
        "title": movie.get("title") or "Untitled",
        "poster_url": valid_poster(movie.get("poster_path") or ""),
        "release_date": movie.get("release_date"),
        "vote_average": movie.get("vote_average"),
    }


def _legacy_details(movie: Movie) -> dict:
    return _local_card(movie) | {
        "overview": movie.overview,
        "runtime": movie.runtime,
        "vote_count": movie.votes,
        "cast": [],
        "trailer_url": None,
        "backdrop_url": None,
        "genres": [{"name": genre} for genre in movie.genres],
    }


@app.get("/")
def root():
    return {"name": "Movie Rec API", "docs": "/docs", "catalog": "/catalog/movies"}


@app.get("/health")
def health():
    return {
        "status": "ok",
        "catalog_size": len(_catalog().movies),
        "live_tmdb": _tmdb_enabled(),
    }


@app.get("/catalog/filters")
def filters():
    catalog = _catalog()
    years = [movie.year for movie in catalog.movies if movie.year is not None]
    return {
        "genres": catalog.genres,
        "languages": catalog.languages,
        "year_from": min(years, default=None),
        "year_to": max(years, default=None),
    }


@app.get("/catalog/movies")
def movies(
    q: Annotated[str, Query(max_length=120)] = "",
    genre: Annotated[list[str] | None, Query()] = None,
    year_from: Annotated[int | None, Query(ge=1800, le=2200)] = None,
    year_to: Annotated[int | None, Query(ge=1800, le=2200)] = None,
    rating: Annotated[float, Query(ge=0, le=10)] = 0,
    min_votes: Annotated[int, Query(ge=0)] = 0,
    language: Annotated[str | None, Query(max_length=12)] = None,
    sort: Sort = "relevance",
    limit: Annotated[int, Query(ge=1, le=60)] = 24,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
):
    _year_range(year_from, year_to)
    result, total = _catalog().search(
        q,
        genres=genre or (),
        year_from=year_from,
        year_to=year_to,
        min_rating=rating,
        min_votes=min_votes,
        language=language,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [m.to_dict() for m in result],
    }


@app.get("/catalog/movies/{movie_id}")
def movie_details(movie_id: int):
    return _movie(movie_id).to_dict()


@app.get("/catalog/movies/{movie_id}/recommendations")
def recommendations(
    movie_id: int,
    mode: Mode = "balanced",
    genre: Annotated[list[str] | None, Query()] = None,
    year_from: Annotated[int | None, Query(ge=1800, le=2200)] = None,
    year_to: Annotated[int | None, Query(ge=1800, le=2200)] = None,
    min_votes: Annotated[int, Query(ge=0)] = 0,
    language: Annotated[str | None, Query(max_length=12)] = None,
    limit: Annotated[int, Query(ge=1, le=30)] = 12,
):
    _year_range(year_from, year_to)
    source = _movie(movie_id)
    picks = _catalog().recommend(
        movie_id,
        mode=mode,
        genres=genre or (),
        year_from=year_from,
        year_to=year_to,
        min_votes=min_votes,
        language=language,
        limit=limit,
    )
    return {
        "movie": source.to_dict(),
        "mode": mode,
        "items": [rec.to_dict() for rec in picks],
    }


# Original routes remain available. Offline routes use historical metadata.
HomeFeed = Literal["trending", "popular", "top_rated", "now_playing", "upcoming"]
FEEDS = {
    "trending": "/trending/movie/day",
    "popular": "/movie/popular",
    "top_rated": "/movie/top_rated",
    "now_playing": "/movie/now_playing",
    "upcoming": "/movie/upcoming",
}


@app.get("/home")
async def home(
    category: HomeFeed = "popular", limit: Annotated[int, Query(ge=1, le=60)] = 24
):
    if _tmdb_enabled():
        cards = []
        for page in range(1, (limit + 19) // 20 + 1):
            data = await _tmdb(FEEDS[category], page=page, language="en-US")
            batch = data.get("results", [])
            cards.extend(_tmdb_card(item) for item in batch if item.get("id"))
            if len(batch) < 20 or len(cards) >= limit:
                break
        return cards[:limit]
    if category not in {"popular", "top_rated"}:
        raise HTTPException(
            503, "Set TMDB_API_KEY for current release and trending feeds."
        )
    order = "rating" if category == "top_rated" else "popular"
    result, _ = _catalog().search(
        sort=order, min_votes=50 if order == "rating" else 0, limit=limit
    )
    return [_local_card(movie) for movie in result]


@app.get("/tmdb/search")
async def tmdb_search(
    query: Annotated[str, Query(min_length=1, max_length=120)],
    page: Annotated[int, Query(ge=1, le=500)] = 1,
):
    if _tmdb_enabled():
        return await _tmdb(
            "/search/movie",
            query=query,
            page=page,
            language="en-US",
            include_adult="false",
        )
    found, total = _catalog().search(query, limit=20, offset=(page - 1) * 20)
    return {
        "page": page,
        "total_results": total,
        "total_pages": (total + 19) // 20,
        "results": [
            {
                "id": m.id,
                "title": m.title,
                "release_date": m.release_date,
                "poster_path": "/" + m.poster_url.rsplit("/", 1)[-1]
                if m.poster_url
                else None,
            }
            for m in found
        ],
    }


@app.get("/movie/id/{tmdb_id}")
async def legacy_movie(tmdb_id: int):
    if _tmdb_enabled():
        movie = await _tmdb(
            f"/movie/{tmdb_id}", language="en-US", append_to_response="credits,videos"
        )
        trailer = next(
            (
                video["key"]
                for video in (movie.get("videos") or {}).get("results", [])
                if video.get("site") == "YouTube"
                and video.get("type") == "Trailer"
                and re.fullmatch(r"[A-Za-z0-9_-]{11}", video.get("key") or "")
            ),
            None,
        )
        return _tmdb_card(movie) | {
            "overview": movie.get("overview"),
            "genres": movie.get("genres") or [],
            "runtime": movie.get("runtime"),
            "vote_count": movie.get("vote_count"),
            "backdrop_url": valid_poster(movie.get("backdrop_path") or ""),
            "trailer_url": f"https://www.youtube.com/watch?v={trailer}"
            if trailer
            else None,
            "cast": [
                {"name": person.get("name"), "character": person.get("character")}
                for person in (movie.get("credits") or {}).get("cast", [])[:8]
                if person.get("name")
            ],
        }
    return _legacy_details(_movie(tmdb_id))


@app.get("/recommend/genre")
async def genre_recs(tmdb_id: int, limit: Annotated[int, Query(ge=1, le=30)] = 12):
    if _tmdb_enabled():
        movie = await _tmdb(f"/movie/{tmdb_id}", language="en-US")
        ids = [
            str(genre["id"]) for genre in movie.get("genres") or [] if genre.get("id")
        ]
        if not ids:
            return []
        data = await _tmdb(
            "/discover/movie",
            with_genres="|".join(ids),
            sort_by="popularity.desc",
            language="en-US",
            include_adult="false",
        )
        return [
            _tmdb_card(item)
            for item in data.get("results", [])
            if item.get("id") and item["id"] != tmdb_id
        ][:limit]
    _movie(tmdb_id)
    return [
        _local_card(rec.movie)
        for rec in _catalog().recommend(tmdb_id, mode="genre", limit=limit)
    ]


def _search_movie(query: str) -> Movie:
    found, _ = _catalog().search(query, limit=1)
    if not found:
        raise HTTPException(404, "No matching title in the local catalog.")
    return found[0]


def _tfidf_items(movie: Movie, top_n: int):
    return [
        {
            "title": rec.movie.title,
            "score": round(rec.score, 4),
            "tmdb": _local_card(rec.movie),
        }
        for rec in _catalog().recommend(movie.id, mode="story", limit=top_n)
    ]


@app.get("/recommend/tfidf")
def tfidf_recs(
    title: Annotated[str, Query(min_length=1, max_length=120)],
    top_n: Annotated[int, Query(ge=1, le=30)] = 12,
):
    return [
        {"title": item["title"], "score": item["score"]}
        for item in _tfidf_items(_search_movie(title), top_n)
    ]


@app.get("/movie/search")
def search_bundle(
    query: Annotated[str, Query(min_length=1, max_length=120)],
    tfidf_top_n: Annotated[int, Query(ge=1, le=30)] = 12,
    genre_limit: Annotated[int, Query(ge=1, le=30)] = 12,
):
    movie = _search_movie(query)
    return {
        "query": query,
        "movie_details": _legacy_details(movie),
        "tfidf_recommendations": _tfidf_items(movie, tfidf_top_n),
        "genre_recommendations": [
            _local_card(rec.movie)
            for rec in _catalog().recommend(movie.id, mode="genre", limit=genre_limit)
        ],
    }
