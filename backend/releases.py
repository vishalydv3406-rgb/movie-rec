"""Public, date-filtered film and TV listings. No profile or account data."""

import asyncio
import calendar
import json
import os
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Response

router = APIRouter(prefix="/api/v1")


class FilmDates(HTMLParser):
    """Read Opening / Title tables, including dates shared across several rows."""

    def __init__(self, region, year, today):
        super().__init__()
        self.region, self.year, self.today = region, year, today
        self.rows = []
        self.active = False
        self.cells = []
        self.cell = None
        self.month = 0
        self.remaining = 0

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.active = False
            self.month = self.remaining = 0
        if tag == "tr":
            self.cells = []
        if tag in ("td", "th"):
            self.cell = ""
            self.span = dict(attrs).get("rowspan", "1")

    def handle_data(self, data):
        if self.cell is not None:
            self.cell += data

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.cells.append((self.cell.strip(), self.span))
            self.cell = None
        if tag != "tr" or not self.cells:
            return
        if self.cells[0][0] == "Opening":
            self.active = True
            return
        if not self.active:
            return
        cells = self.cells
        month = cells[0][0].replace(" ", "")[:3].title()
        if month in calendar.month_abbr[1:] and not self.remaining:
            self.month = list(calendar.month_abbr).index(month)
            cells = cells[1:]
        try:
            if not self.remaining:
                day, span = cells[0]
                self.day = date(self.year, self.month, int(day))
                self.remaining = max(1, min(int(span), 100))
                cells = cells[1:]
            self.remaining -= 1
            title = cells[0][0].split("[")[0].strip()
            if self.day >= self.today and title and title not in ("TBA", "TBD", "—"):
                self.rows.append(
                    dict(
                        title=title,
                        label=title,
                        release_date=self.day.isoformat(),
                        source=self.region,
                        uid=f"{self.region}-{self.year}-{len(self.rows)}",
                    )
                )
        except (IndexError, ValueError, TypeError):
            self.remaining = 0


def listing(source, data, today):
    if source == "TVmaze":
        rows = data
    elif source == "TMDB":
        rows = data["results"]
    else:
        rows = data["metas"]
    for row in rows:
        try:
            tv = source == "TVmaze"
            show = row["show"] if tv else row
            title = show.get("title") or show["name"]
            day = date.fromisoformat(
                (row.get("airdate") or row.get("release_date") or row.get("released") or "")[:10]
            )
            if day < today or not title or (tv and show.get("type") not in ("Scripted", "Animation")):
                continue
            label = title
            if tv:
                label += f" · S{row['season']} E{row.get('number') or 'special'}"
            yield dict(
                title=title,
                label=label,
                release_date=day.isoformat(),
                source=source,
                uid=f"{source}-{row['id']}",
            )
        except (ValueError, TypeError, KeyError, AttributeError):
            continue


@router.get("/releases")
async def releases(response: Response, kind: Literal["movies", "series"] = "movies"):
    today = datetime.now(UTC).date()
    if kind == "movies":
        feeds = [("Cinemeta", "https://v3-cinemeta.strem.io/catalog/movie/last-videos.json", {})]
        for year in {today.year, (today + timedelta(days=120)).year}:
            for region in ("Hindi", "American"):
                feeds.append((region, f"https://en.wikipedia.org/wiki/List_of_{region}_films_of_{year}", {}))
        if os.getenv("TMDB_API_KEY"):
            feeds.append(
                (
                    "TMDB",
                    "https://api.themoviedb.org/3/movie/upcoming",
                    {"api_key": os.environ["TMDB_API_KEY"]},
                )
            )
    else:
        feeds = [
            (
                "TVmaze",
                "https://api.tvmaze.com/schedule",
                {"country": "US", "date": (today + timedelta(days=n)).isoformat()},
            )
            for n in range(4)
        ]
    async with httpx.AsyncClient(
        timeout=5,
        follow_redirects=True,
        headers={"User-Agent": "VishalRangmanch/3.0 (https://github.com/vishalydv3406-rgb/movie-rec)"},
    ) as client:

        async def fetch(source, url, params):
            try:
                r = await client.get(url, params=params)
                r.raise_for_status()
                if source in ("Hindi", "American"):
                    parser = FilmDates(source, int(url[-4:]), today)
                    await asyncio.to_thread(parser.feed, r.text)
                    return parser.rows
                return list(listing(source, r.json(), today))
            except (httpx.HTTPError, KeyError, ValueError, TypeError):
                return None

        results = await asyncio.gather(*(fetch(*feed) for feed in feeds))
    if kind == "movies":
        # Snapshot of the two linked Wikipedia release tables, 29 December 2026.
        available = {(r["source"], r["release_date"][:4]) for rows in results if rows for r in rows}
        backup = json.loads(Path(__file__).with_name("release_dates.json").read_text(encoding="utf8"))
        missing = [
            dict(
                title=title, label=title, source=region, release_date=day, uid=f"snapshot-{n}", snapshot=True
            )
            for n, (day, title, region) in enumerate(backup)
            if day >= today.isoformat() and (region, day[:4]) not in available
        ]
        if missing:
            results.append(missing)
    if all(rows is None for rows in results):
        raise HTTPException(503, "Schedules temporarily unavailable")
    unique = {(i["release_date"], i["label"].casefold()): i for rows in results if rows for i in rows}
    if unique:
        response.headers["Vercel-CDN-Cache-Control"] = "public, s-maxage=1800, stale-while-revalidate=600"
    return sorted(unique.values(), key=lambda i: (i["release_date"], i["label"]))[:80]
