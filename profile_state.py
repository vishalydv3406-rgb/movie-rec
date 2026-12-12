"""Session preferences with a small browser-local persistence component."""

from pathlib import Path
from uuid import uuid4

import streamlit as st
from streamlit.components.v1 import declare_component

from taste import DEFAULT_MODE, DISCOVERY

storage = declare_component("matinee_taste", path=str(Path(__file__).with_name("taste_storage")))


def load_preferences(films):
    state = st.session_state
    state.setdefault("film_ratings", {})
    state.setdefault("discovery_mode", DEFAULT_MODE)
    pending = state.get("profile_command", {})
    event = storage(command=pending, key="browser_taste", default=None)
    if not isinstance(event, dict) or (pending and event.get("token") != pending["token"]):
        return
    state.pop("profile_command", None)
    state.profile_storage = event.get("available") is True
    if not state.profile_storage:
        return
    raw = event.get("ratings", {})
    if isinstance(raw, dict):
        state.film_ratings = {
            int(key): value
            for key, value in raw.items()
            if isinstance(key, str)
            and key.isascii()
            and key.isdecimal()
            and len(key) <= 12
            and int(key) in films
            and value in ("love", "pass")
        }
    mode = event.get("mode")
    state.discovery_mode = mode if isinstance(mode, str) and mode in DISCOVERY else DEFAULT_MODE


def record_preference(movie_id=None, rating=None, mode=None):
    state = st.session_state
    command = state.get("profile_command", {}).copy()
    if movie_id is not None:
        if rating is None:
            state.film_ratings.pop(movie_id, None)
        else:
            state.film_ratings[movie_id] = rating
        command["ratings"] = {**command.get("ratings", {}), str(movie_id): rating}
    if mode is not None:
        state.discovery_mode = mode
        command["mode"] = mode
    command["token"] = uuid4().hex
    state.profile_command = command
