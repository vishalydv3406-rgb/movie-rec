from datetime import date
from unittest.mock import patch

import httpx

from backend import services
from backend.releases import FilmDates, listing

from .conftest import headers, signup


def test_movie_schedule():
    parser = FilmDates("Hindi", 2027, date(2027, 1, 8))
    parser.feed("""<table><tr><th>Opening</th><th>Title</th></tr>
    <tr><td>JAN</td><td>1</td><td>Old</td></tr>
    <tr><td rowspan="2">8</td><td><i>A &amp; B</i></td></tr>
    <tr><td>Second</td></tr></table>""")
    assert [r["title"] for r in parser.rows] == ["A & B", "Second"]
    assert all(r["release_date"] == "2027-01-08" for r in parser.rows)
    assert not list(listing("Cinemeta", {"metas": [{"released": "invalid", "name": "Title"}]}, date.today()))


def test_runtime_gateway(monkeypatch):
    from fastapi import Request

    for key in (
        "OPENAI_API_KEY",
        "AI_GATEWAY_API_KEY",
        "VERCEL_OIDC_TOKEN",
        "VERCEL",
        "NEON_AI_GATEWAY_TOKEN",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("AI_PROVIDER", "vercel")
    req = Request({"type": "http", "headers": [(b"x-vercel-oidc-token", b"invocation")]})
    assert services.ai_config(req) is None
    monkeypatch.setenv("VERCEL", "1")
    assert services.ai_config(req)[1] == "invocation"
    monkeypatch.setenv("AI_PROVIDER", "neon")
    monkeypatch.setenv("NEON_AI_GATEWAY_TOKEN", "branch-secret")
    monkeypatch.setenv("NEON_AI_GATEWAY_BASE_URL", "https://example.org/v1/")
    assert services.ai_config(req) == ("https://example.org/v1", "branch-secret", "gpt-5-4-nano")


def test_gateway(client, monkeypatch):
    for key in ("OPENAI_API_KEY", "OPENAI_MODEL", "AI_GATEWAY_API_KEY", "NEON_AI_GATEWAY_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("AI_PROVIDER", "vercel")
    monkeypatch.setenv("VERCEL_OIDC_TOKEN", "example-secret")
    monkeypatch.setattr(services, "_ai_calls", [])
    path = "/api/v1/assistant"
    data = dict(turns=["What should I watch?"], ids=[157336])
    assert client.post(path, json=data).status_code == 401
    h = headers(signup(client))
    assert client.get("/api/v1/features").json()["calendar"]
    with patch.object(services.httpx, "post") as post:
        post.return_value = httpx.Response(
            200,
            request=httpx.Request("POST", "https://example.org"),
            json={"choices": [{"message": {"content": "Try Interstellar."}}]},
        )
        for _ in range(5):
            assert client.post(path, json=data, headers=h).json() == {"answer": "Try Interstellar."}
        assert client.post(path, json=data, headers=h).status_code == 429
        assert "Interstellar" in post.call_args.kwargs["json"]["messages"][-1]["content"]
        assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer example-secret"
        assert post.call_args.args[0] == "https://ai-gateway.vercel.sh/v1/chat/completions"


def test_free_ai(client, monkeypatch):
    monkeypatch.delenv("AI_PROVIDER", raising=False)
    monkeypatch.setenv("VERCEL_OIDC_TOKEN", "never-send-this")
    monkeypatch.setattr(services, "_ai_calls", [])
    h = headers(signup(client))
    data = dict(turns=["Private name, family animation under two hours"], ids=[862, 157336])
    with patch.object(services.httpx, "post") as post:
        post.return_value = httpx.Response(
            200,
            request=httpx.Request("POST", "https://example.org"),
            json={"choices": [{"message": {"content": "Try Toy Story."}}]},
        )
        assert client.post("/api/v1/assistant", json=data, headers=h).json() == {"answer": "Try Toy Story."}
        assert post.call_args.args[0] == "https://api.apiaifree.com/v1/chat/completions"
        assert post.call_args.kwargs["headers"] == {}
        msg = post.call_args.kwargs["json"]["messages"][-1]["content"]
        assert "Private name" not in msg and "Animation" in msg and "119" in msg
        post.return_value = httpx.Response(429)
        assert client.post("/api/v1/assistant", json=data, headers=h).status_code == 429
