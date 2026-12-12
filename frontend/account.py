"""Session-scoped API client and private screens. No Streamlit data cache for authenticated requests."""

import os
from html import escape

import requests
import streamlit as st
from dotenv import load_dotenv

from taste import DISCOVERY

load_dotenv()
BASE = os.getenv("MATINEE_API_URL", "http://127.0.0.1:8000").rstrip("/") + "/api/v1/"


def active() -> bool:
    return bool(st.session_state.get("tokens"))


def clear():
    for key in list(st.session_state):
        if key in (
            "tokens",
            "account_shelf",
            "track_views",
            "last_view",
            "planner_seed",
            "filters",
            "page",
        ) or key.startswith("member_"):
            st.session_state.pop(key, None)


def call(path: str, method="GET", payload=None, quiet=False):
    state = st.session_state

    def send(endpoint, verb, body):
        headers = {}
        if active() and not endpoint.startswith(("auth/register", "auth/login", "auth/refresh")):
            headers["Authorization"] = "Bearer " + state.tokens["access_token"]
        return requests.request(
            verb, BASE + endpoint, json=body, headers=headers, timeout=(3, 25), allow_redirects=False
        )

    try:
        response = send(path, method, payload)
        if response.status_code == 401 and active():
            refreshed = send("auth/refresh", "POST", {"refresh_token": state.tokens["refresh_token"]})
            if refreshed.status_code == 200:
                state.tokens = refreshed.json()
                response = send(path, method, payload)
            elif refreshed.status_code == 401:
                clear()
                st.query_params.from_dict({"view": "account"})
                st.rerun()
        if 200 <= response.status_code < 300:
            return response.json()
        if not quiet:
            st.warning(
                {
                    401: "Check your username and password.",
                    409: "That username is taken.",
                    422: "Check your entries and try again.",
                    429: "Too many requests. Try again in a minute.",
                    404: "This film is not in the account archive.",
                }.get(response.status_code, "This service is unavailable. Please try again.")
            )
    except (requests.RequestException, ValueError):
        if not quiet:
            st.warning("Unable to reach your library. The guest archive is available without the API.")
    return None


def shelf():
    if "account_shelf" not in st.session_state:
        result = call("watchlists/ids")
        if result is None:
            return {}
        st.session_state.account_shelf = dict.fromkeys(result["ids"])
    return st.session_state.account_shelf


def toggle(movie_id: int):
    current = shelf()
    if movie_id in current:
        if call(f"watchlists/{movie_id}", "DELETE"):
            current.pop(movie_id, None)
    elif call("watchlists", "POST", {"movie_id": movie_id}):
        current[movie_id] = None


def account_page(films, go, masthead):
    if not active():
        masthead("Your cinema", "Save your screenings across devices")
        action = st.radio(
            "Account", ["Sign in", "Create account"], horizontal=True, label_visibility="collapsed"
        )
        with st.form("credentials", clear_on_submit=True):
            username = st.text_input("Username", max_chars=40)
            password = st.text_input("Password", type="password", max_chars=128)
            st.caption(
                "Use 3–40 letters, numbers, dots, hyphens or underscores for the username. Choose a varied password of at least 12 characters."
            )
            submitted = st.form_submit_button(action, type="primary")
        if submitted:
            body = {"username": username.strip(), "password": password}
            if action == "Create account" and not call("auth/register", "POST", body):
                return
            tokens = call("auth/login", "POST", body)
            if tokens:
                clear()
                st.session_state.tokens = tokens
                go("account" if action == "Create account" else "personal")
                st.rerun()
        st.caption("Guest feedback stays in this browser. Your account starts with a separate library.")
        return
    profile = call("users/me")
    if st.button("Sign out"):
        logged_out = call("auth/logout", "POST")
        clear()
        go("archive")
        if not logged_out:
            st.session_state.logout_warning = True
        st.rerun()
    if not profile:
        return
    masthead(profile["display_name"], "Account · " + profile["username"])
    p = profile["preferences"]
    modes = list(DISCOVERY)
    genres = sorted({g for f in films.values() for g in f.genres})
    with st.form("settings"):
        name = st.text_input("Display name", profile["display_name"], max_chars=80)
        choices = st.multiselect(
            "Preferred genres",
            genres,
            p["genres"],
            help="Recommendations must match at least one, or leave empty for all.",
        )
        a, b = st.columns(2)
        maximum = a.number_input("Runtime limit in minutes · 0 for any", 0, 1440, p["max_minutes"] or 0)
        minimum = b.slider("Minimum audience rating", 0.0, 10.0, float(p["min_rating"]), 0.1)
        years = st.slider("Release years", 1800, 2200, (p["start_year"] or 1800, p["end_year"] or 2200))
        mode = st.radio(
            "Discovery range",
            modes,
            index=modes.index(p["mode"]),
            horizontal=True,
            help="Adventurous rewards unfamiliar decades, languages and genres.",
        )
        contribute = st.checkbox(
            "Use my ratings and watched films to help other viewers find recommendations",
            value=p["contribute"],
        )
        if st.form_submit_button("Save settings", type="primary"):
            prefs = dict(
                genres=choices,
                max_minutes=maximum or None,
                min_rating=minimum,
                start_year=years[0] if years[0] > 1800 else None,
                end_year=years[1] if years[1] < 2200 else None,
                mode=mode,
                contribute=contribute,
            )
            if call("users/me", "PATCH", dict(display_name=name, preferences=prefs)):
                go("personal")
                st.rerun()
    st.session_state.track_views = st.checkbox(
        "Remember films I open for the rest of this sign-in", value=st.session_state.get("track_views", False)
    )
    st.caption(
        "Saved activity stays private. Viewing history updates only when enabled or you mark a film watched."
    )


def feedback(film):
    mid = film.id
    info = call(f"ratings/{mid}")
    if info is None:
        return
    if st.session_state.get("track_views") and st.session_state.get("last_view") != mid:
        if call("users/me/history", "POST", dict(movie_id=mid, watched=False)):
            st.session_state.last_view = mid
    reactions = [None, "love", "pass"]
    with st.form(f"member_rating_{mid}"):
        a, b = st.columns(2)
        score = a.selectbox(
            "Your rating",
            [None, 1, 2, 3, 4, 5],
            index=info["score"] or 0,
            format_func=lambda x: "★" * x if x else "Unrated",
        )
        reaction = b.radio(
            "Taste",
            reactions,
            index=reactions.index(info["reaction"]),
            format_func=lambda value: {None: "Neutral", "love": "Love", "pass": "Pass"}[value],
            horizontal=True,
        )
        favourite = st.checkbox("Favourite", value=info["favourite"])
        note = st.text_area("Private review", value=info["review"], max_chars=3000)
        if st.form_submit_button("Save feedback", type="primary"):
            changed = call(
                "ratings", "POST", dict(movie_id=mid, score=score, reaction=reaction, favourite=favourite)
            )
            if changed and note.strip() != info["review"]:
                changed = (
                    call("reviews", "POST", dict(movie_id=mid, body=note))
                    if note.strip()
                    else call(f"reviews/{mid}", "DELETE")
                )
            if changed:
                st.success("Feedback saved.")
    if st.button("Mark as watched", key=f"member_seen_{mid}"):
        if call("users/me/history", "POST", dict(movie_id=mid)):
            st.success("Added to your viewing history.")


def section(title, path, key, grid):
    result = call(path)
    if result and result["items"]:
        st.subheader(title)
        grid(result["items"], key)
    return result


def dashboard(grid, masthead, go):
    profile = call("users/me")
    if not profile:
        return
    prefs = profile["preferences"]
    masthead("For " + profile["display_name"], prefs["mode"])
    st.button("Tune recommendations", on_click=go, args=("account",))
    with st.spinner("Selecting your films…"):
        picks = call("recommendations/personalized?limit=9")
    if picks and picks["items"]:
        choices = picks["items"]
        if len(choices) > 8:
            hidden = choices[-1]
            clue = " · ".join(
                filter(
                    None,
                    [
                        hidden.get("release_date"),
                        f"{hidden['runtime']} minutes" if hidden.get("runtime") else None,
                    ],
                )
            )
            st.markdown(
                f'<section class="mystery"><small>{escape(clue)}</small><h2>Mystery screening</h2>'
                f"<p>{escape(' · '.join(hidden['why']))}</p></section>",
                unsafe_allow_html=True,
            )
            st.button(
                "Reveal the film",
                on_click=go,
                args=("details",),
                kwargs={"id": hidden["tmdb_id"], "source": "archive", "from": "personal"},
            )
        st.subheader("Recommended for you")
        grid(choices[:8], "member_picks")
    if picks and not picks["items"]:
        st.info("No matches yet. Try broadening your genres or runtime.")
    ratings = call("ratings?limit=1&liked=true")
    if ratings and ratings["items"]:
        liked = ratings["items"][0]
        section(
            "Because you liked " + liked["title"],
            f"recommendations/similar/{liked['tmdb_id']}?limit=4",
            "member_similar",
            grid,
        )
    else:
        st.info("Love or rate a film in the archive to shape your next selection.")
    section("Continue exploring", "users/me/history?watched=false&limit=4", "member_continue", grid)
    section("Your watchlist", "watchlists?limit=4", "member_saved", grid)
    if prefs["genres"]:
        genre = st.selectbox("Trending in your favourite genres", prefs["genres"])
        from urllib.parse import quote

        result = call("recommendations/trending?limit=4&genre=" + quote(genre), quiet=True)
        if result and result["items"]:
            grid(result["items"], "member_trending")
        else:
            st.caption("No live matches available for this genre.")
    section("Recently viewed", "users/me/history?viewed=true&limit=4", "member_recent", grid)


def library(films, grid, masthead):
    masthead("My library", "Private collection")
    sources = {
        "Watchlist": "watchlists",
        "Favourites": "ratings?favourites=true",
        "Ratings": "ratings",
        "Watched": "users/me/history?watched=true",
        "Recently viewed": "users/me/history?viewed=true",
        "Movie nights": "plans",
    }
    label = st.radio("Collection", list(sources), horizontal=True, label_visibility="collapsed")
    path = sources[label]
    offset = st.session_state.get("member_page_" + label, 0)
    page = call(path + ("&" if "?" in path else "?") + f"limit=12&offset={offset}")
    if not page:
        return
    if not page["items"]:
        st.info("Nothing saved here yet. Start with a film in the archive.")
    if path == "plans":
        for row in page["items"]:
            movies = [films[i] for i in row["movie_ids"] if i in films]
            total = sum(f.runtime for f in movies) + row["intermission"] * (len(movies) - 1)
            st.subheader(" + ".join(f.title for f in movies))
            st.caption(f"{total} min including {row['intermission']}-minute breaks")
            grid([f.card() for f in movies], f"member_plan_{row['id']}")
    else:
        grid(page["items"], "member_shelf")
    a, b = st.columns(2)
    for col, caption, delta, disabled in [
        (a, "Previous", -12, offset == 0),
        (b, "Next", 12, not page["more"]),
    ]:
        if col.button(caption, disabled=disabled):
            st.session_state["member_page_" + label] = offset + delta
            st.rerun()
