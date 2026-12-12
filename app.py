"""Movie Rec Streamlit UI. Run with: streamlit run app.py."""

import os
import re

import requests
import streamlit as st
from dotenv import load_dotenv

from catalog import DATA_FILE, get_catalog, valid_poster
from watchlist import MAX_ITEMS, export_watchlist, import_watchlist

load_dotenv()
st.set_page_config(page_title="Movie Rec", page_icon="🎬", layout="wide")
PAGE_SIZE = 12
MODES = {"Balanced": "balanced", "Similar story": "story", "Similar genres": "genre"}
SORTS = {
    "Best match": "relevance",
    "Popular": "popular",
    "Top rated": "rating",
    "Newest": "newest",
}
FEEDS = {
    "Trending today": "trending",
    "Popular": "popular",
    "Top rated": "top_rated",
    "Now playing": "now_playing",
    "Upcoming": "upcoming",
}
PAGES = ("Explore", "Movie details", "Watchlist", "Live TMDB")


@st.cache_resource(show_spinner="Loading the local movie catalog…")
def load_catalog():
    return get_catalog(DATA_FILE)


@st.cache_data(ttl=60, show_spinner=False)
def backend_json(path, **params):
    base = (
        (
            os.getenv("MOVIE_REC_API_URL")
            or os.getenv("MOVIE_API_URL")
            or "http://127.0.0.1:8000"
        )
        .strip()
        .rstrip("/")
    )
    result = requests.get(f"{base}{path}", params=params, timeout=8)
    result.raise_for_status()
    return result.json()


try:
    catalog = load_catalog()
except (OSError, ValueError):
    st.error(
        "The local movie catalog could not be opened. Check that movies_metadata.csv is present."
    )
    st.stop()

initial_id = st.query_params.get("movie", "")
initial_id = int(initial_id) if re.fullmatch(r"[0-9]{1,12}", initial_id) else None
if "page" not in st.session_state:
    st.session_state.page = "Movie details" if initial_id else "Explore"
if "movie_id" not in st.session_state:
    st.session_state.movie_id = initial_id
if "show_live_details" not in st.session_state:
    st.session_state.show_live_details = False
if "saved" not in st.session_state:
    st.session_state.saved = []


def clear_page():
    st.session_state.pop("result_page", None)


def change_page():
    if st.session_state.page != "Movie details":
        st.query_params.pop("movie", None)
    elif st.session_state.movie_id:
        st.query_params["movie"] = str(st.session_state.movie_id)


def open_movie(movie_id, live=False):
    st.session_state.movie_id = movie_id
    st.session_state.show_live_details = live
    st.session_state.page = "Movie details"
    st.query_params["movie"] = str(movie_id)


def toggle_saved(movie_id):
    saved = st.session_state.saved
    if movie_id in saved:
        saved.remove(movie_id)
    elif len(saved) < MAX_ITEMS:
        saved.append(movie_id)
    else:
        st.session_state.watchlist_full = True


with st.sidebar:
    st.header("🎬 Movie Rec")
    st.radio("Navigation", PAGES, key="page", on_change=change_page)
    show_posters = st.checkbox(
        "Show posters", value=True, help="Poster images require internet access."
    )
    st.divider()
    st.caption(f"{len(catalog.movies):,} titles in the local catalog")
    st.caption(f"{len(st.session_state.saved)} movies in your watchlist")
    with st.expander("About & credits"):
        st.write("Recommendations use the bundled historical movie metadata.")
        st.write(
            "This product uses the TMDB API but is not endorsed or certified by TMDB."
        )
        st.link_button("The Movie Database", "https://www.themoviedb.org/")

if st.session_state.pop("watchlist_full", False):
    st.warning(
        f"Your watchlist holds up to {MAX_ITEMS} movies. Remove one before adding another."
    )


def metadata(movie):
    return " · ".join(
        str(value)
        for value in (
            movie.year,
            ", ".join(movie.genres[:3]),
            f"{movie.rating:.1f}/10" if movie.votes else None,
        )
        if value
    )


def movie_card(movie, prefix, reason=None):
    with st.container(border=True):
        if show_posters and movie.poster_url:
            st.image(movie.poster_url, width="stretch")
        st.text(movie.title)
        if note := metadata(movie):
            st.text(note)
        if reason:
            st.text(reason)
        st.button(
            "Details",
            key=f"{prefix}_open_{movie.id}",
            on_click=open_movie,
            args=(movie.id,),
        )
        saved = movie.id in st.session_state.saved
        st.button(
            "Remove" if saved else "Save",
            key=f"{prefix}_save_{movie.id}",
            on_click=toggle_saved,
            args=(movie.id,),
        )


def render_grid(items, prefix, explain=False):
    for i in range(0, len(items), 3):
        for col, item in zip(st.columns(3), items[i : i + 3]):
            with col:
                if explain:
                    reasons = []
                    if item.shared_genres:
                        reasons.append("Genres: " + ", ".join(item.shared_genres))
                    if item.shared_terms:
                        reasons.append("Story terms: " + ", ".join(item.shared_terms))
                    movie_card(item.movie, prefix, " | ".join(reasons))
                else:
                    movie_card(item, prefix)


def discovery_filters(prefix, on_change=None):
    one, two, three = st.columns((2, 2, 1.2))
    with one:
        genres = st.multiselect(
            "Genres",
            catalog.genres,
            key=f"{prefix}_genres",
            on_change=on_change,
            help="Matches all selected genres.",
        )
    with two:
        language = st.selectbox(
            "Original language",
            ("any", *catalog.languages),
            key=f"{prefix}_language",
            on_change=on_change,
            format_func=lambda code: "Any language" if code == "any" else code.upper(),
        )
    with three:
        min_votes = st.selectbox(
            "Minimum votes",
            (0, 50, 100, 500, 1000),
            key=f"{prefix}_votes",
            on_change=on_change,
            format_func=lambda votes: "Any" if not votes else f"{votes:,}",
        )
    choices = sorted({m.year for m in catalog.movies if m.year is not None})
    year_from = year_to = None
    if len(choices) > 1:
        low, high = choices[0], choices[-1]
        start, end = st.slider(
            "Release years",
            low,
            high,
            (low, high),
            key=f"{prefix}_years",
            on_change=on_change,
        )
        if (start, end) != (low, high):
            year_from, year_to = start, end
    return {
        "genres": genres,
        "language": None if language == "any" else language,
        "min_votes": min_votes,
        "year_from": year_from,
        "year_to": year_to,
    }


def explore():
    st.title("Find your next movie")
    st.caption(
        "Search the local catalog, narrow it down, then open any film for explainable picks."
    )
    query = st.text_input(
        "Search by title",
        key="search",
        max_chars=120,
        placeholder="Try The Dark Knight, Jumanji, or Toy Story",
        on_change=clear_page,
    )
    with st.expander("Filters and sorting", expanded=True):
        filters = discovery_filters("explore", clear_page)
        left, right = st.columns(2)
        with left:
            rating = st.slider(
                "Minimum rating",
                0.0,
                10.0,
                0.0,
                0.5,
                key="min_rating",
                on_change=clear_page,
            )
        with right:
            sort = st.selectbox(
                "Sort by", tuple(SORTS), key="sort_by", on_change=clear_page
            )
    page = st.session_state.get("result_page", 0)
    result, total = catalog.search(
        query,
        **filters,
        min_rating=rating,
        sort=SORTS[sort],
        limit=PAGE_SIZE,
        offset=page * PAGE_SIZE,
    )
    if not result:
        st.info("No movies match. Try a shorter title or relax one of the filters.")
        return
    st.caption(
        f"Showing {page * PAGE_SIZE + 1}–{page * PAGE_SIZE + len(result)} of {total:,} movies"
    )
    render_grid(result, "explore")
    back, forward, _ = st.columns((1, 1, 3))
    back.button(
        "Previous",
        disabled=page == 0,
        on_click=st.session_state.update,
        kwargs={"result_page": max(page - 1, 0)},
    )
    forward.button(
        "Next",
        disabled=(page + 1) * PAGE_SIZE >= total,
        on_click=st.session_state.update,
        kwargs={"result_page": page + 1},
    )


def live_details(movie_id):
    try:
        data = backend_json(f"/movie/id/{movie_id}")
    except (OSError, ValueError, requests.RequestException):
        st.info("Live movie details are unavailable right now.")
        return
    st.subheader("Live TMDB details")
    st.text(data.get("title") or "Untitled")
    date = data.get("release_date")
    runtime = data.get("runtime")
    rating = data.get("vote_average")
    info = [
        str(x)
        for x in (
            date,
            f"{runtime} minutes" if runtime else None,
            f"{rating:.1f}/10" if isinstance(rating, (int, float)) else None,
        )
        if x
    ]
    if info:
        st.text(" · ".join(info))
    if film_cast := [p["name"] for p in data.get("cast", []) if p.get("name")]:
        st.text("Cast: " + ", ".join(film_cast))
    if re.fullmatch(
        r"https://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]{11}",
        data.get("trailer_url") or "",
    ):
        st.link_button("Watch trailer", data["trailer_url"])
    if movie_id not in catalog.by_id:
        if show_posters and data.get("poster_url"):
            st.image(data["poster_url"], width=240)
        st.text(data.get("overview") or "No synopsis is available.")
        st.caption(
            "This release is not in the historical catalog, so local matches and saves are unavailable."
        )


def details():
    movie_id = st.session_state.movie_id
    movie = catalog.by_id.get(movie_id)
    if not movie:
        if movie_id and st.session_state.show_live_details:
            live_details(movie_id)
        else:
            st.info("Open a movie from Explore or the optional Live TMDB tab.")
        return
    st.header(movie.label)
    left, right = st.columns((1, 3))
    with left:
        if show_posters and movie.poster_url:
            st.image(movie.poster_url, width="stretch")
    with right:
        st.text(metadata(movie))
        if movie.runtime:
            st.text(f"{movie.runtime} minutes")
        st.text(movie.overview or "No synopsis is available.")
        saved = movie.id in st.session_state.saved
        st.button(
            "Remove from watchlist" if saved else "Save to watchlist",
            key="detail_save",
            on_click=toggle_saved,
            args=(movie.id,),
        )
    if st.session_state.show_live_details:
        live_details(movie.id)
    st.divider()
    st.subheader("Find similar movies")
    mode = st.radio("Rank matches by", tuple(MODES), horizontal=True, key="match_mode")
    with st.expander("Refine recommendations"):
        filters = discovery_filters("recommend")
    picks = catalog.recommend(movie.id, mode=MODES[mode], **filters, limit=9)
    if not picks:
        st.info("No close matches satisfy these filters.")
        return
    st.caption(
        "Each suggestion shows the genres or story terms it shares with this film."
    )
    render_grid(picks, "similar", explain=True)


def watchlist():
    st.title("Your watchlist")
    st.caption(
        "Saved in this session. Export a CSV to keep it or import one to pick up where you left off."
    )
    saved = [
        catalog.by_id[movie_id]
        for movie_id in st.session_state.saved
        if movie_id in catalog.by_id
    ]
    if saved:
        st.download_button(
            "Export watchlist CSV",
            export_watchlist(saved),
            file_name="movie-rec-watchlist.csv",
            mime="text/csv",
        )
        render_grid(saved, "watchlist")
    else:
        st.info("No movies saved yet. Use Save on any movie to add it.")
    with st.expander("Import a watchlist"):
        upload = st.file_uploader("Watchlist CSV", type=["csv"], key="watchlist_upload")
        if st.button("Import CSV", disabled=upload is None):
            try:
                incoming = import_watchlist(upload.getvalue(), catalog.by_id)
                merged = list(dict.fromkeys([*st.session_state.saved, *incoming]))
                st.session_state.saved = merged[:MAX_ITEMS]
                st.rerun()
            except ValueError as error:
                st.error(str(error))


def live():
    st.title("Live TMDB")
    st.caption(
        "Fresh releases and trends. This optional tab requires the API server and a TMDB key."
    )
    query = st.text_input(
        "Search live titles", placeholder="Leave blank to browse a feed", max_chars=120
    )
    feed = st.selectbox("Feed", tuple(FEEDS), disabled=bool(query.strip()))
    try:
        if not backend_json("/health").get("live_tmdb"):
            st.info(
                "Set TMDB_API_KEY in the FastAPI server environment to enable this tab."
            )
            return
        if query.strip():
            response = backend_json("/tmdb/search", query=query.strip())
            cards = [
                {
                    "tmdb_id": movie.get("id"),
                    "title": movie.get("title"),
                    "poster_url": valid_poster(movie.get("poster_path") or ""),
                }
                for movie in response.get("results", [])[:12]
            ]
        else:
            cards = backend_json("/home", category=FEEDS[feed], limit=12)
    except (OSError, ValueError, requests.RequestException):
        st.info(
            "The live service is unavailable. Explore, recommendations, and watchlists still work."
        )
        return
    if not cards:
        st.info("No live movies found.")
    cards_by_id = {card.get("tmdb_id"): card for card in cards}
    cards = [
        card
        for movie_id, card in cards_by_id.items()
        if isinstance(movie_id, int) and movie_id > 0
    ]
    for i in range(0, len(cards), 3):
        for col, card in zip(st.columns(3), cards[i : i + 3]):
            with col, st.container(border=True):
                movie_id = card["tmdb_id"]
                if show_posters and card.get("poster_url"):
                    st.image(card["poster_url"], width="stretch")
                st.text(card.get("title") or "Untitled")
                st.button(
                    "Details",
                    key=f"live_{movie_id}",
                    on_click=open_movie,
                    args=(movie_id, True),
                )


{
    "Explore": explore,
    "Movie details": details,
    "Watchlist": watchlist,
    "Live TMDB": live,
}[st.session_state.page]()
