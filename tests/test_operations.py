from unittest.mock import patch

import fakeredis
import httpx
import redis
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend import cache, tasks
from backend.db import Login, User, now
from scripts.evaluate import metrics

from .conftest import headers, signup


def test_metrics_math():
    assert metrics([1, 2], {1, 2}, {1: {"Drama"}, 2: {"Comedy"}}, 2) == [1, 1, 1, 1, 1, 1]
    assert metrics([], {1}, {}, 2) == [0] * 6


def test_cache_and_roles(client, monkeypatch):
    store = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(cache, "client", lambda: store)
    url = "/api/v1/recommendations/personalized?limit=3"
    alice = headers(signup(client))
    bob = headers(signup(client, "bob"))
    assert client.get("/api/v1/admin/metrics", headers=alice).status_code == 403
    assert client.get("/api/v1/admin/recommendation-evaluation").status_code == 401
    with patch("backend.recommend.compute", return_value=[]) as fn:
        for h in [alice, alice, bob]:
            assert client.get(url, headers=h).json() == {"items": []}
        assert fn.call_count == 2
        client.post("/api/v1/watchlists", json={"movie_id": 1}, headers=alice)
        client.get(url, headers=alice)
        assert fn.call_count == 3
    with Session(client.app.state.engine) as session:
        session.query(User).filter_by(username="alice").update({"admin": True})
        session.commit()
    stats = client.get("/api/v1/admin/metrics", headers=alice).json()
    assert stats["cache"]["personal"]["hit"] >= 1
    assert client.get("/api/v1/admin/recommendation-evaluation", headers=alice).status_code == 200
    assert "matinee_cache_total" in client.get("/metrics").text
    monkeypatch.setattr(store, "get", lambda *a: (_ for _ in ()).throw(redis.ConnectionError()))
    assert len(client.get(url, headers=bob).json()["items"]) == 3


def test_external_feed(client, monkeypatch):
    calls = []
    monkeypatch.setenv("TMDB_API_KEY", "fixture")
    store = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(cache, "client", lambda: store)

    async def mock_get(self, url, params):
        calls.append(url)
        data = {
            "id": 862,
            "title": "Toy Story",
            "genres": [{"id": 35}],
            "credits": {"cast": [{"name": "Actor"}]},
            "videos": {"results": [{"type": "Trailer", "site": "YouTube", "key": "example"}]},
        }
        return httpx.Response(
            200, json=data if url.endswith("/862") else {"results": [data]}, request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(httpx.AsyncClient, "get", mock_get)
    for _ in range(2):
        assert client.get("/home").json()[0]["tmdb_id"] == 862
    assert len(calls) == 1
    data = client.get("/movie/search", params={"query": "Toy Story"}).json()
    assert data["movie_details"]["trailer_url"].endswith("example")
    assert data["tfidf_recommendations"]
    assert client.get("/api/v1/recommendations/trending").status_code == 200


def test_outage(client, monkeypatch):
    def failed():
        raise OperationalError("hidden", None, Exception("internal"))

    with monkeypatch.context() as scoped:
        scoped.setattr(client.app.state.engine, "connect", failed)
        response = client.get("/ready")
    assert response.status_code == 503 and "internal" not in response.text
    assert client.get("/health").status_code == 200


def test_cleanup(client, monkeypatch):
    signup(client)
    engine = client.app.state.engine
    with Session(engine) as db:
        db.query(Login).update({"expires": now() - 1})
        db.commit()
    monkeypatch.setattr(tasks, "make_engine", lambda *a: engine)
    assert tasks.cleanup.run()["sessions"] == 1
    assert tasks.cleanup.run()["sessions"] == 0
    assert tasks.sync.run()["skipped"]
    assert tasks.trending.run()["skipped"]
