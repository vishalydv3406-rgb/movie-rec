"""Reusable planner screen with exact and fast selection."""

import streamlit as st

from planner import Options, plan

from . import account


def save(cards, pause, saved):
    if account.active():
        ids = [m["tmdb_id"] for m in cards]
        if not account.call("plans", "POST", dict(movie_ids=ids, intermission=pause)):
            return False
        for mid in ids:
            if mid not in saved:
                account.toggle(mid)
        return True
    saved.update({m["tmdb_id"]: m for m in cards})
    return True


def build(films, first, budget, pause, grid, saved):
    a, b, c = st.columns(3)
    count = a.number_input("Films including opener", 2, 6, 3)
    maximum = b.number_input("Max minutes per film", 1, 1440, max(180, min(1440, first.runtime)))
    minimum = c.slider("Minimum rating", 0.0, 10.0, 6.0, 0.5)
    st.caption("Genres, decades and minimum rating apply to the films after your opener.")
    left, right = st.columns(2)
    genres = left.multiselect(
        "Include any of these genres", sorted({g for f in films.values() for g in f.genres})
    )
    decades = right.multiselect(
        "Release decades",
        sorted({f.year // 10 * 10 for f in films.values() if f.year}, reverse=True),
        format_func=lambda d: f"{d}s",
    )
    shared = left.checkbox("Share one genre across all films", True)
    group = right.checkbox("Favour and group franchise entries")
    mode = st.radio(
        "Selection",
        ["Best fit", "Quick picks"],
        horizontal=True,
        help="Best fit maximizes the sum of weighted ratings, shared genres and franchise bonuses. Quick picks uses a greedy ranking.",
    )
    opts = Options(
        opening_id=first.id,
        budget=budget,
        count=count,
        intermission=pause,
        genres=genres,
        decades=decades,
        min_rating=minimum,
        max_minutes=maximum,
        shared=shared,
        franchises=group,
    )
    result = plan(films, opts, mode == "Best fit")
    if not result:
        st.info("No programme fits. Check the opener’s runtime or loosen one of the filters.")
        return
    cards = result["items"]
    durations = " + ".join(str(m["runtime"]) for m in cards)
    st.subheader(f"{result['total']} min · {result['spare']} min to spare")
    st.write(
        f"{durations} minutes of film + {count - 1} × {pause} min intermission = **{result['total']} min**"
    )
    grid(cards, "schedule")
    if st.button("Save movie night" if account.active() else "Save programme to watchlist", type="primary"):
        if save(cards, pause, saved):
            st.success(
                "Saved in your library." if account.active() else "Films saved to your session watchlist."
            )
