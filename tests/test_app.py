from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"


def test_search_details_save_and_remove():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    at.text_input(key="search").set_value("Toy Story").run()
    assert not at.exception
    at.button(key="explore_open_862").click().run()
    assert not at.exception
    assert at.query_params["movie"] in ("862", ["862"])
    assert any("Toy Story (1995)" in item.value for item in at.header)
    at.button(key="detail_save").click().run()
    assert at.session_state.saved == [862]
    at.radio(key="page").set_value("Watchlist").run()
    assert not at.exception
    assert any("Your watchlist" in title.value for title in at.title)
    at.button(key="watchlist_save_862").click().run()
    assert not at.exception
    assert at.session_state.saved == []


def test_movie_deep_link():
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["movie"] = "862"
    at.run()
    assert not at.exception
    assert any("Toy Story (1995)" in item.value for item in at.header)
