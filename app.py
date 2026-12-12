"""Vishal Rangmanch film archive, double-feature planner and live TMDB listings."""

import os
import re
from datetime import date
from html import escape
from pathlib import Path
from zlib import crc32

import requests
import streamlit as st
from dotenv import load_dotenv

from catalog import SORTS, discover, load_catalog, pairings
from frontend import account, programme
from profile_state import load_preferences, record_preference
from taste import DISCOVERY, decade, recommendations

load_dotenv()
API_BASE = os.getenv("MOVIE_API_URL", "https://movie-rec-466x.onrender.com").rstrip("/")
TMDB_IMG = "https://image.tmdb.org/t/p/w500"
st.set_page_config(page_title="Vishal Rangmanch · Film archive", page_icon="🎞️", layout="wide")
st.markdown(
    f"<style>{Path(__file__).with_name('programme.css').read_text(encoding='utf-8')}</style>",
    unsafe_allow_html=True,
)


@st.cache_resource
def archive():
    return load_catalog()


@st.cache_data(ttl=300, show_spinner=False)
def api_request(base, path, params):
    response = requests.get(base + path, params=params, timeout=(4, 20))
    response.raise_for_status()
    return response.json()


def live_data(path, **params):
    try:
        return api_request(API_BASE, path, params)
    except (requests.RequestException, ValueError):
        st.warning(
            "The live movie service is unavailable. You can still browse and plan in the film archive."
        )
        return None


films = archive()
signed_in = account.active()
saved = account.shelf() if signed_in else st.session_state.setdefault("watchlist", {})
if not signed_in:
    load_preferences(films)
views = {
    "archive": "Film archive",
    "personal": "For you",
    "planner": "Double features",
    "watchlist": "My library" if signed_in else "Watchlist",
    "live": "Live listings",
    "account": "Settings" if signed_in else "Sign in",
}


def go(view, **params):
    st.query_params.from_dict({"view": view, **params})


def masthead(title, note):
    st.markdown(
        f'<header class="masthead"><strong>{escape(title)}</strong><small>{escape(note)}</small></header>',
        unsafe_allow_html=True,
    )


def poster(title, url):
    layer = ""
    if url and re.fullmatch(r"https://image\.tmdb\.org/t/p/(?:w\d+|original)/[\w.-]+", url):
        layer = f'<i style="background-image:url({url})"></i>'
    cover = crc32(title.encode("utf-8")) % 4
    return f'<div class="poster cover-{cover}" aria-hidden="true"><span>{escape(title)}</span>{layer}</div>'


def metadata(card):
    parts = []
    year = (card.get("release_date") or "")[:4]
    if year:
        parts.append(year)
    if card.get("runtime"):
        parts.append(f"{card['runtime']} min")
    if card.get("vote_average"):
        parts.append(f"★ {card['vote_average']:.1f}")
    return " · ".join(parts)


def open_card(card):
    current = st.query_params.get("view", "archive")
    origin = current if current in views else st.query_params.get("from", "archive")
    go("details", id=card["tmdb_id"], source=card.get("source", "live"), **{"from": origin})


def save_button(card, key):
    movie_id = card["tmdb_id"]
    if signed_in and movie_id not in films:
        temporary = st.session_state.setdefault("member_live", {})
        if st.button("Remove session save" if movie_id in temporary else "Save for this session", key=key):
            if movie_id in temporary:
                del temporary[movie_id]
            else:
                temporary[movie_id] = card
            st.rerun()
        return
    label = "Remove saved film" if movie_id in saved else "＋ Watchlist"
    if st.button(label, key=key, use_container_width=True):
        if signed_in:
            account.toggle(movie_id)
        elif movie_id in saved:
            del saved[movie_id]
        else:
            saved[movie_id] = card
        st.rerun()


def grid(cards, key):
    columns = st.session_state.get("grid_columns", 4)
    for offset in range(0, len(cards), columns):
        for column, card in zip(st.columns(columns), cards[offset : offset + columns], strict=False):
            movie_id = card["tmdb_id"]
            with column:
                title = escape(card["title"])
                art = poster(card["title"], card.get("poster_url"))
                st.markdown(
                    f'<article class="film-card">{art}<h3>{title}</h3>'
                    f"<small>{escape(metadata(card))}</small></article>",
                    unsafe_allow_html=True,
                )
                if card.get("why"):
                    st.caption(" · ".join(card["why"]))
                if card.get("score") and "reaction" in card:
                    st.caption("Your rating · " + "★" * card["score"])
                st.button(
                    "Film details",
                    key=f"{key}_open_{offset}_{movie_id}",
                    use_container_width=True,
                    on_click=open_card,
                    args=(card,),
                )
                save_button(card, f"{key}_save_{offset}_{movie_id}")


def plan_with(film):
    st.session_state.planner_seed = film.id
    go("planner")


def personal_picks():
    ratings = st.session_state.film_ratings
    mode = st.session_state.discovery_mode
    signature = (tuple(sorted(ratings.items())), tuple(sorted(saved)), mode)
    if st.session_state.get("picks_signature") != signature:
        st.session_state.personal_slate = recommendations(films, ratings, mode, excluded=saved)
        st.session_state.picks_signature = signature
    return st.session_state.personal_slate


def feedback(film, key):
    current = st.session_state.film_ratings.get(film.id)
    a, b = st.columns(2)
    a.button(
        "Undo love" if current == "love" else "♥ Love",
        key=f"{key}_love_{film.id}",
        on_click=record_preference,
        args=(film.id, None if current == "love" else "love"),
        use_container_width=True,
    )
    b.button(
        "Undo pass" if current == "pass" else "Pass",
        key=f"{key}_pass_{film.id}",
        on_click=record_preference,
        args=(film.id, None if current == "pass" else "pass"),
        use_container_width=True,
    )


def taste_editor(ratings, show_preview=False):
    query = st.text_input("Find a film to rate", placeholder="Enter any archive title").strip()
    if query:
        choices = [f.id for f in discover(films.values(), query, order="Most rated")[:40]]
    else:
        choices = [i for i in (129, 20453, 603, 194, 862, 769, 346, 120467, 637, 157336) if i in films]
    if choices:
        chosen = st.selectbox("Choose a film", choices, format_func=film_label)
        film = films[chosen]
        if show_preview:
            art = poster(film.title, film.poster)
            genres = escape(" · ".join(film.genres))
            st.markdown(
                f'<section class="taste-preview">{art}<div><small>{genres}</small>'
                f"<h2>{escape(film.title)}</h2><p>{escape(film.overview)}</p></div></section>",
                unsafe_allow_html=True,
            )
        feedback(film, "editor")
    else:
        st.caption("No titles found. Try a shorter search.")
    if ratings:
        rated = st.selectbox(
            "Edit your feedback",
            [None, *sorted(ratings, key=lambda i: films[i].title)],
            format_func=lambda i: (
                "Choose a rated film"
                if i is None
                else f"{film_label(i)} · {'Loved' if ratings[i] == 'love' else 'Passed'}"
            ),
        )
        if rated is not None:
            feedback(films[rated], "history")


def film_label(movie_id):
    film = films[movie_id]
    return f"{film.title} ({film.year or 'year unknown'})"


def change_discovery():
    record_preference(mode=st.session_state.discovery_input)


def personal_page():
    ratings = st.session_state.film_ratings
    loved = sum(value == "love" for value in ratings.values())
    masthead("For you", f"{loved} loved · {len(ratings) - loved} passed")
    if not loved:
        st.subheader("Which film do you love?")
        st.write("Choose one favorite to get your first recommendations. Add more as you explore.")
        taste_editor(ratings, show_preview=True)
    else:
        with st.expander("Add favorites or edit your taste"):
            taste_editor(ratings)
        st.session_state.discovery_input = st.session_state.discovery_mode
        st.radio(
            "Discovery range",
            list(DISCOVERY),
            horizontal=True,
            key="discovery_input",
            on_change=change_discovery,
            help="Adventurous gives more weight to new genres, languages, decades and films with fewer votes.",
        )
        picks = personal_picks()
        if not picks:
            st.info("No eligible films remain for these preferences. Try adding a different favorite.")
        else:
            mystery = picks[-1]
            film = mystery.film
            revealed = st.session_state.get("revealed_film") == film.id
            clue = " · ".join(
                str(part)
                for part in (
                    f"{decade(film)}s" if film.year else None,
                    f"{film.runtime} min" if film.runtime else None,
                    *film.genres[:2],
                )
                if part
            )
            heading = film.title if revealed else "Mystery screening"
            st.markdown(
                f'<section class="mystery"><small>{escape(clue)}</small><h2>{escape(heading)}</h2>'
                f"<p>{escape(mystery.connection)} {escape(mystery.discovery)}</p></section>",
                unsafe_allow_html=True,
            )
            if revealed:
                st.button("View mystery film", on_click=open_card, args=(film.card(),))
                feedback(film, "mystery")
            elif st.button("Reveal the film"):
                st.session_state.revealed_film = film.id
                st.rerun()
            if len(picks) > 1:
                st.subheader("Your next screenings")
            for pick in picks[:-1]:
                film = pick.film
                with st.container(border=True):
                    art, info = st.columns([1, 4])
                    art.markdown(poster(film.title, film.poster), unsafe_allow_html=True)
                    with info:
                        st.subheader(film.title)
                        st.caption(metadata(film.card()))
                        st.write(pick.connection)
                        st.caption(pick.discovery)
                        st.button(
                            "Film details", key=f"pick_{film.id}", on_click=open_card, args=(film.card(),)
                        )
                        feedback(film, "pick")
    if st.session_state.get("profile_storage"):
        st.caption("Your taste is saved in this browser.")
    else:
        st.caption("Your taste is available for this session.")


def archive_page():
    masthead("The film archive", f"{len(films):,} titles")
    featured_ids = [i for i in (120467, 129, 157336, 769, 194, 862, 603) if i in films]
    feature = (
        films[featured_ids[date.today().toordinal() % len(featured_ids)]]
        if featured_ids
        else next(iter(films.values()))
    )
    feature_label = "Film of the day"
    picks = [] if signed_in else personal_picks()
    if picks:
        feature = picks[0].film
        feature_label = "Picked for you"
    art = poster(feature.title, feature.poster)
    st.markdown(
        f'<section class="spotlight"><div><span class="eyebrow">{feature_label}</span>'
        f"<h2>{escape(feature.title)}</h2><p>{escape(feature.overview)}</p>"
        f'<div class="meta">{escape(metadata(feature.card()))}</div></div>{art}</section>',
        unsafe_allow_html=True,
    )
    if picks:
        st.caption(picks[0].connection)
    st.button("Explore featured film", key="featured", on_click=open_card, args=(feature.card(),))

    st.subheader("Browse the collection")
    previous = st.session_state.get("filters", ("", (), None, 0.0, None, "Audience favorites"))
    # Restore widgets after opening a film. Streamlit removes hidden widgets between views.
    if "archive_query" not in st.session_state:
        for key, value in zip(
            ("archive_query", "genres", "decade", "min_rating", "max_runtime", "sort"), previous, strict=True
        ):
            st.session_state[key] = list(value) if key == "genres" else value
    query = st.text_input("Title search", placeholder="Search the archive…", key="archive_query")
    with st.expander("Filter and sort"):
        a, b, c = st.columns(3)
        all_genres = sorted({g for f in films.values() for g in f.genres})
        decades = sorted({f.year // 10 * 10 for f in films.values() if f.year}, reverse=True)
        genres = a.multiselect("Genres (match all)", all_genres, key="genres")
        decade = b.selectbox(
            "Decade", [None, *decades], format_func=lambda d: f"{d}s" if d else "All decades", key="decade"
        )
        length = c.selectbox(
            "Maximum runtime",
            [None, 90, 120, 150, 180],
            format_func=lambda n: f"{n} minutes" if n else "Any runtime",
            key="max_runtime",
        )
        a, b = st.columns(2)
        rating = a.slider("Minimum audience rating", 0.0, 10.0, step=0.5, key="min_rating")
        order = b.selectbox("Sort by", list(SORTS), key="sort")
    matches = discover(films.values(), query, genres, decade, rating, length, order)
    signature = (query, tuple(genres), decade, rating, length, order)
    if st.session_state.get("filters") != signature:
        st.session_state.filters = signature
        st.session_state.page = 0
    if not matches:
        st.info("No films match these filters. Try a broader title or a different decade.")
        return
    page = st.session_state.get("page", 0)
    start = page * 12
    last = min(start + 12, len(matches))
    st.caption(f"{start + 1:,}–{last:,} of {len(matches):,} films")
    grid([f.card() for f in matches[start:last]], "archive")
    prev, nxt = st.columns(2)
    if prev.button("← Previous page", disabled=page == 0):
        st.session_state.page = page - 1
        st.rerun()
    if nxt.button("Next page →", disabled=last >= len(matches)):
        st.session_state.page = page + 1
        st.rerun()


def planner_page():
    masthead("Movie night", "Two to six films · One programme")
    advanced = st.radio(
        "Planner", ["Double feature", "Optimized programme"], horizontal=True, label_visibility="collapsed"
    )
    search = st.text_input("Find your opening film", placeholder="Type a title, or pick an audience favorite")
    choices = [f.id for f in discover(films.values(), search, order="Most rated") if f.runtime][:60]
    if not choices:
        st.info("No matching films with a known runtime. Try another title.")
        return
    seed = st.session_state.get("planner_seed")
    if not search.strip() and seed in films and films[seed].runtime and seed not in choices:
        choices.insert(0, seed)
    selected = st.selectbox(
        "Opening film",
        choices,
        index=choices.index(seed) if seed in choices else 0,
        format_func=lambda i: (
            f"{films[i].title} ({films[i].year or 'year unknown'}) · {films[i].runtime} min"
        ),
    )
    st.session_state.planner_seed = selected
    first = films[selected]
    a, b = st.columns(2)
    budget = a.slider(
        "Total time available (minutes)", 120, 1440 if advanced == "Optimized programme" else 480, 300, step=5
    )
    pause = b.selectbox("Intermission (minutes)", [0, 10, 15, 20, 30], index=2)
    if advanced == "Optimized programme":
        programme.build(films, first, budget, pause, grid, saved)
        return
    options = pairings(first, films.values(), budget, pause)
    st.subheader("Choose the second film")
    st.caption("Ranked by shared genres, then by audience rating weighted by vote count.")
    if not options:
        st.info("No matching second film fits. Increase your time or choose a shorter opening film.")
        return
    for film, shared in options:
        with st.container(border=True):
            pic, info = st.columns([1, 4])
            pic.markdown(poster(film.title, film.poster), unsafe_allow_html=True)
            with info:
                st.subheader(film.title)
                st.caption(metadata(film.card()))
                st.write("Shared genres · " + ", ".join(shared))
                total = first.runtime + pause + film.runtime
                st.write(
                    f"{first.runtime} min + {pause} min break + {film.runtime} min = **{total} min**"
                    f"  ·  {budget - total} min to spare"
                )
                both_saved = first.id in saved and film.id in saved
                if st.button(
                    "Both films saved" if both_saved else "Save both to watchlist",
                    key=f"pair_{first.id}_{film.id}",
                    disabled=both_saved,
                ):
                    programme.save([first.card(), film.card()], pause, saved)
                    st.rerun()


def live_cards(payload):
    raw = payload.get("results", []) if isinstance(payload, dict) else payload or []
    cards = {}
    for movie in raw:
        movie_id = movie.get("tmdb_id") or movie.get("id")
        if not movie_id or not movie.get("title"):
            continue
        card = dict(movie, tmdb_id=int(movie_id), source="live")
        if not card.get("poster_url") and movie.get("poster_path"):
            card["poster_url"] = TMDB_IMG + movie["poster_path"]
        cards[card["tmdb_id"]] = card
    return list(cards.values())


def live_page():
    masthead("Live listings", "From TMDB")
    query = st.text_input("Search TMDB", placeholder="Look up a movie title").strip()
    if query:
        if len(query) < 2:
            st.caption("Enter at least two characters.")
            return
        data = live_data("/tmdb/search", query=query)
    else:
        category = st.selectbox(
            "Feed",
            ["trending", "popular", "top_rated", "now_playing", "upcoming"],
            format_func=lambda s: s.replace("_", " ").title(),
        )
        data = live_data("/home", category=category, limit=24)
    cards = live_cards(data)
    if query and cards:
        options = {card["tmdb_id"]: card for card in cards[:10]}
        jump_key = f"jump_{query}"

        def open_result():
            selected = st.session_state[jump_key]
            if selected in options:
                open_card(options[selected])

        st.selectbox(
            "Jump to a result",
            [None, *options],
            format_func=lambda i: (
                "Select a film" if i is None else f"{options[i]['title']} · {metadata(options[i])}"
            ),
            key=jump_key,
            on_change=open_result,
        )
    if data is not None and not cards:
        st.info("No movies found.")
    grid(cards, "live")


def live_recommendations(movie_id, title):
    bundle = live_data("/movie/search", query=title, tfidf_top_n=8, genre_limit=8)
    if bundle and bundle.get("movie_details", {}).get("tmdb_id") == movie_id:
        similar = live_cards(
            [item["tmdb"] for item in bundle.get("tfidf_recommendations", []) if item.get("tmdb")]
        )
        if similar:
            st.subheader("Similar storylines")
            grid([card for card in similar if card["tmdb_id"] != movie_id], "story")
        genre = bundle.get("genre_recommendations", [])
    else:
        genre = live_data("/recommend/genre", tmdb_id=movie_id, limit=8)
    if genre:
        st.subheader("In the same genre")
        grid(live_cards(genre), "genre")


def details_page():
    try:
        movie_id = int(st.query_params.get("id", ""))
    except ValueError:
        st.info("Select a film in the archive or live listings.")
        return
    origin = st.query_params.get("from", "archive")
    if origin not in views:
        origin = "archive"
    st.button(f"← {views[origin]}", key="back", on_click=go, args=(origin,))
    film = films.get(movie_id)
    local = st.query_params.get("source") == "archive"
    if local and not film:
        st.info("This film is unavailable in the archive.")
        return
    data = {}
    if not local:
        data = live_data(f"/movie/id/{movie_id}") or {}
        if not data and not film:
            return
    card = dict(film.card()) if film else {}
    card.update({k: v for k, v in data.items() if v is not None and v != ""})
    card["source"] = "archive" if local else "live"
    masthead(card["title"], "Archive record" if local or not data else "Live record")
    left, right = st.columns([1, 3], gap="large")
    left.markdown(poster(card["title"], card.get("poster_url")), unsafe_allow_html=True)
    with right:
        st.subheader(metadata(card) or "Film details")
        genres = [g["name"] for g in data.get("genres", [])] or (film.genres if film else ())
        st.caption(" · ".join(genres))
        if data.get("tagline"):
            st.write(data["tagline"])
        st.write(data.get("overview") or (film.overview if film else "") or "Synopsis unavailable.")
        if data.get("cast"):
            st.caption("Cast · " + ", ".join(p["name"] for p in data["cast"] if p.get("name")))
        if data.get("trailer_url"):
            st.link_button("Watch trailer ↗", data["trailer_url"])
        save_button(card, "detail_save")
        if film:
            if signed_in:
                account.feedback(film)
            else:
                feedback(film, "detail")
        if film and film.runtime:
            st.button("Build a double feature", on_click=plan_with, args=(film,))
        if local:
            st.button(
                "Open live details and recommendations",
                on_click=go,
                args=("details",),
                kwargs={"id": movie_id, "source": "live", "from": origin},
            )
    if data.get("backdrop_url"):
        with st.expander("Film still"):
            st.image(data["backdrop_url"], use_column_width=True)
    if data:
        live_recommendations(movie_id, card["title"])
    elif signed_in and film:
        account.section("Similar films", f"recommendations/similar/{film.id}?limit=4", "member_related", grid)


view = st.query_params.get("view", "archive")
if st.query_params.get("id"):
    view = "details"
if view == "home":  # Existing links opened the live feed.
    view = "live"

brand, personal, profile, menu = st.columns([3, 1, 1, 1])
profile.button(views["account"], key="login_link", on_click=go, args=("account",), use_container_width=True)
brand.markdown('<div class="wordmark">Vishal Rangmanch</div>', unsafe_allow_html=True)
personal.button("For you", key="for_you", use_container_width=True, on_click=go, args=("personal",))
with menu.popover("Menu", use_container_width=True):
    for name, label in views.items():
        if name == "watchlist":
            label += f" ({len(saved)})"
        st.button(
            label,
            key=f"nav_{name}",
            type="primary" if name == view else "secondary",
            use_container_width=True,
            on_click=go,
            args=(name,),
        )
    st.slider("Grid columns", 3, 8, 4, key="grid_columns")

if st.session_state.pop("logout_warning", False):
    st.warning("Local session cleared. The server could not confirm token revocation.")
if view == "account":
    account.account_page(films, go, masthead)
elif view == "personal" and signed_in:
    account.dashboard(grid, masthead, go)
elif view == "watchlist" and signed_in:
    account.library(films, grid, masthead)
    if st.session_state.get("member_live"):
        st.subheader("Live titles saved for this session")
        grid(list(st.session_state.member_live.values()), "member_live_list")
elif view == "personal":
    personal_page()
elif view == "planner":
    planner_page()
elif view == "live":
    live_page()
elif view == "details":
    details_page()
elif view == "watchlist":
    masthead("My watchlist", f"{len(saved)} saved this session")
    if saved:
        grid(list(saved.values()), "saved")
    else:
        st.info("Save a film from the archive, a live listing, or a double feature to start your watchlist.")
else:
    archive_page()
