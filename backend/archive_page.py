"""Read-only landing page for the standalone API, including serverless deployments."""

from html import escape

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse

from catalog import discover

from .ml import catalog
from .recommend import similar_rows

router = APIRouter()


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def archive_page(q: str = Query("", max_length=160), similar: int | None = Query(None, gt=0)):
    films = catalog()
    if similar is not None:
        matches = [films[r["tmdb_id"]] for r in similar_rows(similar, 12)]
        heading = "More like " + films[similar].title
    else:
        matches = discover(films.values(), q)[:12]
        heading = "Search results" if q.strip() else "Audience favourites"
    cards = []
    for film in matches:
        title = escape(film.title)
        poster = (
            f'<img loading="lazy" alt="" src="{escape(film.poster)}" onerror="this.remove()">'
            if film.poster
            else ""
        )
        cards.append(f"""<a class="film" href="/?similar={film.id}">
          <div><em>{title}</em>{poster}</div>
          <strong>{title}</strong><small>{film.year or "—"} · ★ {film.rating:.1f} · Find similar →</small></a>""")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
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
    <h1>The film archive</h1><p>Search {len(films):,} titles or choose a film to find similar stories.</p>
    <form action="/"><input name="q" aria-label="Film title" placeholder="Search the archive…" maxlength="160" value="{escape(q)}">
    <button>Search</button></form><h2>{escape(heading)}</h2>
    <section>{"".join(cards) or "<p>No matches. Try a shorter title.</p>"}</section></body></html>"""
