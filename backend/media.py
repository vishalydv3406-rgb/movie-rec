"""On-demand public searches and private browser library."""

import asyncio
import os
import re
import unicodedata
from collections import OrderedDict
from difflib import SequenceMatcher
from functools import lru_cache
from heapq import nlargest
from time import monotonic
from typing import Literal
from urllib.parse import quote, urlparse

import httpx
from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from starlette.concurrency import run_in_threadpool

from . import auth, cache
from .archive_page import artwork, imdb_ids, searchable
from .db import MediaEntry, now
from .library import DB, Limit, Offset, Owner

router = APIRouter(tags=["Discovery"])
External = Literal["series", "music", "anime", "novels", "cinema"]
SOURCES = {
    "series": "https://api.tvmaze.com/search/shows",
    "anime": "https://kitsu.app/api/edge/anime",
    "novels": "https://openlibrary.org/search.json",
    "music": "https://itunes.apple.com/search",
    "cinema": "https://v3-cinemeta.strem.io/catalog/movie/top/search=",
}


def image_url(value):
    try:
        u = urlparse(value or "")
        host = u.hostname or ""
        if re.fullmatch(
            r"https://books\.google\.com/books/content\?vid=ISBN[0-9X]{10,13}&printsec=frontcover&img=1&zoom=1",
            value or "",
        ):
            return value
        if u.scheme == "https" and any(
            host == domain or host.endswith("." + domain)
            for domain in ("tvmaze.com", "kitsu.app", "mzstatic.com", "openlibrary.org", "metahub.space")
        ):
            return value
    except ValueError:
        pass
    return ""


def parse(kind, data):
    results = []

    def add(
        identifier, title, subtitle, poster, rating=None, video=None, minutes=None, genres=None, backup=None
    ):
        identifier = str(identifier or "").split("/")[-1]
        if not title or not re.fullmatch(r"[\w-]{1,64}", identifier):
            return
        results.append(
            dict(
                kind=kind,
                id=identifier,
                title=title[:500],
                subtitle=str(subtitle or "")[:320],
                poster=image_url(poster)[:1024],
                backup=image_url(backup)[:1024],
                rating=rating,
                minutes=minutes,
                genres=genres or [],
                video=video if video and re.fullmatch(r"[\w-]{11}", video) else None,
            )
        )

    if kind == "series":
        for hit in data:
            s = hit["show"]
            add(
                (s.get("externals") or {}).get("imdb") or s["id"],
                s["name"],
                (s.get("premiered") or "")[:4],
                (s.get("image") or {}).get("medium"),
                s.get("rating", {}).get("average"),
                minutes=s.get("averageRuntime") or s.get("runtime"),
                genres=s.get("genres"),
                backup=(s.get("image") or {}).get("original"),
            )
    elif kind == "cinema":
        for film in data["metas"]:
            add(film["id"], film["name"], film.get("releaseInfo"), film.get("poster"), film.get("imdbRating"))
    elif kind == "anime":
        for row in data["data"]:
            a = row["attributes"]
            if a.get("nsfw") or a.get("ageRating") == "R18":
                continue
            before = len(results)
            add(
                row["id"],
                a["canonicalTitle"],
                (a.get("startDate") or "")[:4],
                (a.get("posterImage") or {}).get("medium") or (a.get("posterImage") or {}).get("small"),
                round(float(a["averageRating"]) / 10, 1) if a.get("averageRating") else None,
                a.get("youtubeVideoId"),
                minutes=a.get("episodeLength"),
                backup=(a.get("posterImage") or {}).get("large"),
            )
            if len(results) > before:
                titles = a.get("titles") or {}
                results[-1]["alias"] = next(
                    (
                        titles[k][:500]
                        for k in ("en", "en_us", "en_jp", "ja_jp")
                        if titles.get(k) and titles[k] != a["canonicalTitle"]
                    ),
                    "",
                )
                if a.get("subtype") in ("movie", "TV"):
                    results[-1]["anime_type"] = "Movie" if a["subtype"] == "movie" else "Show"
    elif kind == "novels":
        for b in data["docs"]:
            author = ", ".join((b.get("author_name") or [])[:2])
            isbn = next(
                (
                    v
                    for v in b.get("isbn") or []
                    if isinstance(v, str) and re.fullmatch(r"\d{13}|\d{9}[\dX]", v)
                ),
                None,
            )
            google = (
                f"https://books.google.com/books/content?vid=ISBN{isbn}&printsec=frontcover&img=1&zoom=1"
                if isbn
                else ""
            )
            edition = b.get("cover_edition_key")
            alternate = (
                f"https://covers.openlibrary.org/b/olid/{edition}-M.jpg?default=false" if edition else ""
            )
            cover = (
                f"https://covers.openlibrary.org/b/id/{b['cover_i']}-M.jpg?default=false"
                if b.get("cover_i")
                else ""
            )
            add(
                b["key"],
                b.get("title"),
                author or b.get("first_publish_year"),
                cover or google or alternate,
                backup=google if cover and google else alternate,
            )
    else:
        for item in data["results"]:
            if item.get("trackExplicitness") == "explicit":
                continue
            add(
                item.get("trackId"),
                item.get("trackName"),
                item.get("artistName") if kind == "music" else (item.get("releaseDate") or "")[:4],
                (item.get("artworkUrl100") or item.get("artworkUrl60") or "").replace(
                    "100x100bb", "300x300bb"
                ),
                backup=item.get("artworkUrl60"),
                minutes=round(item["trackTimeMillis"] / 60000, 1) if item.get("trackTimeMillis") else None,
                genres=[item["primaryGenreName"]] if item.get("primaryGenreName") else [],
            )
    return results


def normalize_title(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if c.isalnum())


@lru_cache(maxsize=1)
def title_index():
    return [(normalize_title(title), film) for title, film in searchable()[1]]


def close_titles(term, rows):
    """Bound fuzzy work to a short list of titles with common character pairs."""
    pairs = set(zip(term, term[1:], strict=False))

    def hits(title):
        return sum(pair in pairs for pair in zip(title, title[1:], strict=False))

    candidates = nlargest(
        60,
        ((title, film) for title, film in rows if abs(len(title) - len(term)) <= max(2, len(term) // 3)),
        key=lambda row: hits(row[0]),
    )
    matcher = SequenceMatcher(None, "", term, autojunk=False)
    ranked = []
    for title, film in candidates:
        matcher.set_seq1(title)
        score = matcher.ratio()
        if score >= 0.76:
            ranked.append((score, film))
    return [f for _, f in sorted(ranked, key=lambda pair: pair[0], reverse=True)[:8]]


@router.get("/discover/films")
def films(
    q: str = Query("", max_length=160),
    offset: Offset = 0,
    limit: Limit = 24,
    minimum: float = Query(0, ge=0, le=10),
    fuzzy: bool = True,
):
    term = normalize_title(q)
    titles = title_index()
    if q.strip() and not term:
        titles = searchable()[1]
        term = q.strip().casefold()
    exact = []
    prefix = []
    rest = []
    for title, f in titles:
        if f.rating >= minimum and term in title:
            (exact if title == term else prefix if title.startswith(term) else rest).append(f)
    rows = exact + prefix + rest
    approximate = False
    if not rows and fuzzy and 4 <= len(term) <= 48:
        rows = close_titles(term, ((title, f) for title, f in titles if f.rating >= minimum))
        approximate = bool(rows)
    return {
        "approximate": approximate,
        "total": len(rows),
        "items": [
            dict(
                kind="films",
                id=str(f.id),
                title=f.title,
                subtitle=str(f.year or ""),
                rating=f.rating,
                **artwork(f.id, f.poster),
            )
            for f in rows[offset : offset + limit]
        ],
    }


_SEASON = re.compile(
    r"^(.+?)(?:[\s:–-]+(season|s)\s*[:.-]?\s*|\s+)(0?[1-9]\d?)$",
    re.IGNORECASE,
)


async def search_series(client, query):
    """Resolve season suffixes without treating a real numbered show as a season."""

    async def shows(title):
        response = await client.get(SOURCES["series"], params={"q": title})
        response.raise_for_status()
        return response.json()

    match = _SEASON.fullmatch(query)
    if not match:
        return parse("series", await shows(query))
    title = match[1].strip()
    number = int(match[3])
    if match[2]:
        original = []
        base = await shows(title)
    else:
        raw, base = await asyncio.gather(shows(query), shows(title), return_exceptions=True)
        if isinstance(raw, Exception) and isinstance(base, Exception):
            raise raw
        original = [] if isinstance(raw, Exception) else raw
        if any(normalize_title(h["show"]["name"]) == normalize_title(query) for h in original):
            return parse("series", original)
        if isinstance(base, Exception):
            return parse("series", original)
    matches = [h for h in base if normalize_title(h["show"]["name"]) == normalize_title(title)]
    if not matches:
        return parse("series", original or base)
    results = parse("series", matches)
    if not results:
        return []
    item = results[0]
    show_id = matches[0]["show"]["id"]
    try:
        response = await client.get(f"https://api.tvmaze.com/shows/{int(show_id)}/seasons", timeout=3)
        response.raise_for_status()
        season = next((s for s in response.json() if s["number"] == number), None)
    except (httpx.HTTPError, TypeError, KeyError, ValueError):
        item["why"] = "Showing the series · Season details unavailable"
        return results
    if season is None:
        item["why"] = f"Season {number} isn't listed · Showing the series"
        return results
    item["season"] = number
    details = [f"Season {number}"]
    if year := (season.get("premiereDate") or "")[:4]:
        details.append(year)
    if count := season.get("episodeOrder"):
        details.append(f"{count} episodes")
    item["subtitle"] = " · ".join(details)
    if poster := image_url((season.get("image") or {}).get("medium")):
        item["backup"] = item["poster"] or item["backup"]
        item["poster"] = poster
    return results


# Only shared, unauthenticated catalog responses belong here.
_recent: OrderedDict[str, tuple[float, list]] = OrderedDict()


@router.get("/discover/{kind}")
async def discover_external(kind: External, q: str = Query(min_length=1, max_length=120, pattern=r"\S")):
    q = q.strip()
    params = {"q": q}
    url = SOURCES[kind]
    if kind == "anime":
        params = {"filter[text]": q, "page[limit]": 20}
    elif kind == "cinema":
        url += quote(q, safe="") + ".json"
        params = {}
    elif kind == "novels":
        params = dict(
            q=f"({q}) AND subject:fiction",
            fields="key,title,author_name,first_publish_year,cover_i,cover_edition_key,isbn",
            limit=48,
        )
    elif kind == "music":
        params = dict(term=q, entity="song", limit=48, explicit="No")
    name = cache.key("discovery", "seasons1" if kind == "series" else "covers5", kind, q.casefold())
    hit = _recent.get(name)
    if hit and hit[0] > monotonic():
        _recent.move_to_end(name)
        return {"items": hit[1], "total": len(hit[1])}
    result = await run_in_threadpool(cache.read, name)
    if result is None:
        try:
            async with httpx.AsyncClient(
                timeout=7,
                headers={
                    "User-Agent": "VishalRangmanch/3.0 (https://github.com/vishalydv3406-rgb/movie-rec)"
                },
            ) as client:
                if kind == "series":
                    result = await search_series(client, q)
                else:
                    res = await client.get(url, params=params)
                    res.raise_for_status()
                    result = parse(kind, res.json())
        except (httpx.HTTPError, TypeError, KeyError, ValueError, AttributeError):
            raise HTTPException(502, "Catalog temporarily unavailable") from None
        await run_in_threadpool(cache.write, name, result, 900)
    if result:
        _recent[name] = (monotonic() + 600, result)
        if len(_recent) > 192:
            _recent.popitem(last=False)
    return {"items": result, "total": len(result)}


@router.get("/trailer/{kind}/{identifier}")
async def trailer(kind: Literal["films", "series", "cinema"], identifier: str):
    imdb = imdb_ids().get(identifier, "") if kind == "films" else identifier
    if not re.fullmatch(r"tt[0-9]{6,12}", imdb):
        return {"video": None}
    media_type = "series" if kind == "series" else "movie"
    name = cache.key("trailer", media_type, imdb)
    hit = await run_in_threadpool(cache.read, name)
    if hit is not None:
        return hit
    try:
        async with httpx.AsyncClient(timeout=5, follow_redirects=True) as client:
            response = await client.get(f"https://v3-cinemeta.strem.io/meta/{media_type}/{imdb}.json")
            response.raise_for_status()
            meta = response.json()["meta"]
            ids = [row.get("source") for row in meta.get("trailers", []) if row.get("type") == "Trailer"]
            ids.extend(row.get("ytId") for row in meta.get("trailerStreams", []))
            result = {"video": next((v for v in ids if v and re.fullmatch(r"[\w-]{11}", v)), None)}
            for field in ("director", "cast", "genres", "runtime", "country", "description"):
                value = meta.get(field)
                if isinstance(value, list):
                    result[field] = ", ".join(str(v) for v in value[:4])
                elif isinstance(value, str):
                    result[field] = value[: 650 if field == "description" else 200]
    except (httpx.HTTPError, TypeError, KeyError, ValueError, AttributeError):
        return {"video": None}
    await run_in_threadpool(cache.write, name, result, 86400)
    return result


class Entry(auth.Payload):
    kind: External
    id: str = Field(pattern=r"^[\w-]{1,64}$")
    title: str = Field(min_length=1, max_length=500)
    subtitle: str = Field("", max_length=320)
    poster: str = Field("", max_length=1024)
    score: int | None = Field(None, ge=1, le=5)
    saved: bool


@router.post("/media")
def update_entry(body: Entry, db: DB, user: Owner):
    if body.poster and not image_url(body.poster):
        raise HTTPException(422, "Unknown image host")
    identity = (user.id, body.kind, body.id)
    if not body.saved and not body.score:
        row = db.get(MediaEntry, identity)
        if row:
            db.delete(row)
    else:
        values = body.model_dump(exclude={"id", "kind"})
        values["updated"] = now()
        insert = pg_insert if db.bind.dialect.name == "postgresql" else sqlite_insert
        stmt = insert(MediaEntry).values(user_id=user.id, kind=body.kind, external_id=body.id, **values)
        db.execute(stmt.on_conflict_do_update(index_elements=["user_id", "kind", "external_id"], set_=values))
    db.commit()
    return body


@router.get("/media")
def media_entries(db: DB, user: Owner, limit: Limit = 50, offset: Offset = 0):
    rows = db.scalars(
        select(MediaEntry)
        .where(MediaEntry.user_id == user.id)
        .order_by(MediaEntry.updated.desc(), MediaEntry.kind, MediaEntry.external_id)
        .limit(limit + 1)
        .offset(offset)
    ).all()
    return {
        "more": len(rows) > limit,
        "items": [
            Entry(
                id=r.external_id,
                kind=r.kind,
                title=r.title,
                poster=r.poster,
                subtitle=r.subtitle,
                saved=r.saved,
                score=r.score,
            )
            for r in rows[:limit]
        ],
    }


def browser_only(request):
    if (
        request.headers.get("x-matinee") != "browser"
        or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
    ):
        raise HTTPException(403, "Same-origin browser required")


def set_tokens(response, tokens, request):
    secure = (
        request.url.scheme == "https"
        or bool(os.getenv("VERCEL"))
        or os.getenv("APP_ENV") == "production"
        and request.url.hostname not in ("localhost", "127.0.0.1")
    )
    for name, value, ttl in [
        ("access", tokens.access_token, 900),
        ("refresh", tokens.refresh_token, 2592000),
    ]:
        response.set_cookie(
            "matinee_" + name,
            value,
            httponly=True,
            samesite="strict",
            secure=secure,
            path="/api/v1/" if name == "access" else "/api/v1/browser/",
            max_age=ttl,
        )
    return {"authenticated": True}


@router.post("/browser/login")
def sign_in(body: auth.Credentials, request: Request, response: Response, db: DB):
    browser_only(request)
    return set_tokens(response, auth.login(body, request, db), request)


@router.post("/browser/refresh")
def renew(request: Request, response: Response, db: DB):
    browser_only(request)
    token = request.cookies.get("matinee_refresh", "")
    if not 32 <= len(token) <= 128:
        raise auth.denied()
    return set_tokens(response, auth.rotate(auth.Refresh(refresh_token=token), request, db), request)


@router.post("/browser/logout")
def sign_out(request: Request, response: Response, db: DB):
    browser_only(request)
    token = request.cookies.get("matinee_refresh")
    if token:
        db.query(auth.Login).filter_by(refresh_hash=auth.digest(token)).delete()
        db.commit()
    response.delete_cookie("matinee_access", path="/api/v1/")
    response.delete_cookie("matinee_refresh", path="/api/v1/browser/")
    return {"logged_out": True}
