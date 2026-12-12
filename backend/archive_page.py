"""Read-only landing page for the standalone API, including serverless deployments."""

import gzip
import json
from functools import lru_cache
from html import escape
from pathlib import Path
from typing import NamedTuple

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse

router = APIRouter()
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
        cards.append(f"""<a class="film" href="/?similar={film.id}">
          <div><em>{title}</em>{poster}</div>
          <strong>{title}</strong><small>{film.year or "—"} · ★ {film.rating:.1f} · Find similar →</small></a>""")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <link rel="preconnect" href="https://image.tmdb.org">
    <title>Matinée · Film archive</title>
    <style>
    body{{background:#16181a;color:#f8f3e9;font:16px/1.5 system-ui;margin:3% auto;padding:0 5%;max-width:1120px}}
    header,form{{display:flex;align-items:center;gap:1rem}}header{{justify-content:space-between}}
    a{{color:#ffcc73;text-decoration:none}}a:hover strong{{text-decoration:underline}}
    header a:first-child{{font:bold italic 2rem Georgia}}h1{{font:italic bold clamp(2.5rem,6vw,5rem) Georgia;margin:2rem 0 .5rem}}
    input,button{{font:inherit;padding:.8rem 1rem;border-radius:.5rem;border:1px solid #505451}}
    input{{background:#24292b;color:white;flex:1;min-width:0}}button{{background:#ffcc73;cursor:pointer}}
    section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(42%,165px),1fr));gap:24px 16px}}
    .film{{color:inherit;max-width:260px}}.film div{{aspect-ratio:2/3;display:grid;place-items:center;
    background:linear-gradient(145deg,#46776b,#26333d);position:relative;border-radius:8px;overflow:hidden;margin-bottom:10px}}
    em{{font:italic bold 1.3rem Georgia;padding:12px;overflow-wrap:anywhere}}img{{position:absolute;width:100%;height:100%;object-fit:cover}}
    small{{color:#e4c891;display:block}}p{{color:#b9c9c7}}
    </style></head><body><header><a href="/">Matinée</a><a href="/docs">API docs ↗</a></header>
    <h1>The film archive</h1><p>Search {count:,} titles or choose a film to find similar stories.</p>
    <form action="/"><input name="q" aria-label="Film title" placeholder="Search the archive…" maxlength="160" value="{escape(q)}">
    <button>Search</button></form><h2>{escape(heading)}</h2>
    <section>{"".join(cards) or "<p>No matches. Try a shorter title.</p>"}</section></body></html>"""
