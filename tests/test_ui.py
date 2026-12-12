from pathlib import Path
from urllib.parse import urlsplit

import requests
from streamlit.testing.v1 import AppTest

from .conftest import signup


def test_screens(client, monkeypatch):
    def local(method, url, **kwargs):
        parsed = urlsplit(url)
        assert parsed.hostname == "127.0.0.1"
        return client.request(
            method, parsed.path + "?" + parsed.query, json=kwargs["json"], headers=kwargs["headers"]
        )

    monkeypatch.setattr(requests, "request", local)
    signup(client)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=45).run()
    assert not app.exception
    app.text_input(key="archive_query").set_value("Toy Story").run()
    assert any("Toy Story" in element.value for element in app.markdown)
    app.button(key="nav_planner").click().run()
    app.radio[0].set_value("Optimized programme").run()
    assert not app.exception
    app.button(key="login_link").click().run()
    app.text_input[0].set_value("alice")
    app.text_input[1].set_value("example for tests 123!")
    next(
        btn for btn in app.button if btn.label == "Sign in" and str(btn.key).startswith("FormSubmitter")
    ).click().run()
    assert not app.exception and app.session_state["tokens"]
    assert any(t.value == "Recommended for you" for t in app.subheader)
    app.button(key="login_link").click().run()
    assert not app.exception
    next(btn for btn in app.button if btn.label == "Sign out").click().run()
    assert not app.exception and "tokens" not in app.session_state
