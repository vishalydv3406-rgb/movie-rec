"""Fast initial render for the web archive."""

import gzip
import json
import os
from functools import lru_cache
from html import escape
from pathlib import Path
from string import Template
from typing import NamedTuple

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse

router = APIRouter()
TEMPLATE = Template(Path(__file__).with_name("archive.html").read_text(encoding="utf8"))
INDEX = Path(__file__).with_name("archive.json.gz")


class Card(NamedTuple):
    id: int
    title: str
    year: int
    rating: float
    poster: str
    related: list[int]


@lru_cache(maxsize=1)
def featured():
    # The first line is small enough to serve a cold homepage in a single read.
    with gzip.open(INDEX, "rb") as stream:
        count, rows = json.loads(stream.readline())
    return count, [Card(*row) for row in rows]


@lru_cache(maxsize=1)
def searchable():
    with gzip.open(INDEX, "rb") as stream:
        stream.readline()
        films = {row[0]: Card(*row) for row in json.load(stream)}
    return films, [(film.title.casefold(), film) for film in films.values()]


def search(term):
    _, titles = searchable()
    exact, others = [], []
    for title, film in titles:
        if term == title:
            exact.append(film)
            if len(exact) == 12:
                break
        elif len(others) < 12 and term in title:
            others.append(film)
    return (exact + others)[:12]


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def archive_page(q: str = Query("", max_length=160), similar: int | None = Query(None, gt=0)):
    count, matches = featured()
    heading = "Audience favourites"
    if similar is not None:
        films, _ = searchable()
        if similar not in films:
            raise HTTPException(404, "Film missing from archive")
        matches = [films[mid] for mid in films[similar].related]
        heading = "More like " + films[similar].title
    elif q.strip():
        matches = search(q.strip().casefold())
        heading = "Search results"
    cards = []
    for i, film in enumerate(matches):
        title = escape(film.title)
        loading = "eager" if i < 4 else "lazy"
        priority = "high" if i == 0 else "auto"
        poster = (
            f'<img loading="{loading}" fetchpriority="{priority}" decoding="async" alt="" '
            f'src="https://image.tmdb.org/t/p/w185/{escape(film.poster)}" '
            f'srcset="https://image.tmdb.org/t/p/w342/{escape(film.poster)} 2x" onerror="this.remove()">'
            if film.poster
            else ""
        )
        cards.append(f"""<a class="film" data-id="{film.id}" data-year="{film.year}" data-rating="{film.rating}" href="/?similar={film.id}">
          <div><em>{title}</em>{poster}</div>
          <strong>{title}</strong><small>{film.year or "—"} · ★ {film.rating:.1f} · Find similar →</small></a>""")
    return TEMPLATE.substitute(
        device="true"
        if os.getenv("VERCEL")
        and not (os.getenv("DATABASE_URL", "").startswith("postgres") and os.getenv("JWT_SECRET"))
        else "false",
        count=f"{count:,}",
        query=escape(q),
        heading=escape(heading),
        cards="".join(cards) or "<p>No matches. Try a shorter title.</p>",
    )
