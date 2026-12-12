from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import create_engine, inspect, text

from backend import services
from backend.bootstrap import HEAD, migrate

from .conftest import headers, signup


def test_migration():
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        migrate(conn)
        migrate(conn)
        assert "progress" in inspect(conn).get_table_names()
        assert conn.scalar(text("select version_num from alembic_version")) == HEAD
    with create_engine("sqlite://").begin() as conn:
        conn.execute(text("create table unrelated(id integer)"))
        with pytest.raises(ValueError):
            migrate(conn)


def test_google(client, monkeypatch):
    monkeypatch.setenv("VERCEL_PROJECT_PRODUCTION_URL", "testserver.example")
    monkeypatch.delenv("PUBLIC_ORIGIN", raising=False)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "example")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test")
    client.base_url = httpx.URL("https://testserver.example/")
    start = client.get("/api/v1/google/start", follow_redirects=False)
    args = parse_qs(urlsplit(start.headers["location"]).query)
    assert args["redirect_uri"] == ["https://testserver.example/api/v1/google/callback"]
    assert args["code_challenge_method"] == ["S256"]
    assert client.get(services.callback + "?code=x&state=bad").status_code == 400

    class Provider:
        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, url, data):
            assert data["code_verifier"]
            return httpx.Response(200, request=httpx.Request("POST", url), json={"access_token": "test"})

        def get(self, url, headers):
            return httpx.Response(
                200, request=httpx.Request("GET", url), json={"sub": "stable", "name": "Viewer"}
            )

    with patch.object(services.httpx, "Client", Provider):
        response = client.get(services.callback + "?code=x&state=" + args["state"][0], follow_redirects=False)
    assert response.status_code == 303
    assert client.get("/api/v1/users/me", headers={"X-Matinee": "browser"}).json()["display_name"] == "Viewer"


def test_opaque_session(client):
    client.app.state.secret = None
    first = signup(client)
    assert client.get("/api/v1/users/me", headers=headers(first)).is_success
    second = client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]}).json()
    assert client.get("/api/v1/users/me", headers=headers(first)).status_code == 401
    assert client.get("/api/v1/users/me", headers=headers(second)).is_success
    assert client.post("/api/v1/auth/logout", headers=headers(second)).is_success
    assert client.get("/api/v1/users/me", headers=headers(second)).status_code == 401


def test_club(client):
    a, b = headers(signup(client)), headers(signup(client, "bob"))
    path = "/api/v1/club"
    saved = dict(kind="films", id="157336", title="Test", progress=50, collection="Friday")
    assert client.post(path + "/progress", headers=a, json=saved).json()["item"]["title"] == "Interstellar"
    assert not client.get(path + "/progress", headers=b).json()["items"]
    assert client.get(path + "/members/alice", headers=b).status_code == 404
    assert client.post(
        path + "/profile", headers=a, json={"avatar": "🎭", "public": True, "playlist": [157336]}
    ).is_success
    assert client.post(path + "/members/alice?enabled=true", headers=b).json()["following"]
    uid = client.post(
        path + "/discussion/157336", headers=a, json={"body": "Good film", "spoiler": True}
    ).json()["id"]
    assert client.delete(path + "/post/" + uid, headers=b).status_code == 404
    code = client.post(path + "/rooms", json={"ids": [157336, 862]}, headers=a).json()["code"]
    url = path + "/rooms/" + code
    for h, mid in [(a, 862), (b, 862), (a, 157336)]:
        assert client.post(url + "/" + str(mid), headers=h).is_success
    assert [x["votes"] for x in client.get(url, headers=a).json()["items"]] == [1, 1]
    assert client.delete(path + "/account?confirm=alice", headers=a).is_success
    assert client.get(url, headers=b).status_code == 404
    assert client.get("/api/v1/users/me", headers=a).status_code == 401
