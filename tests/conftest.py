import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from backend.db import Base, Genre, Movie
from backend.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TMDB_API_KEY", "")
    monkeypatch.setenv("REDIS_URL", "")
    monkeypatch.setenv("APP_ENV", "test")
    url = os.getenv("MATINEE_TEST_URL", f"sqlite:///{tmp_path}/test.db")
    app = create_app(url)
    if not url.startswith("sqlite:") and not app.state.engine.url.database.endswith("_test"):
        raise ValueError("Use a disposable database ending in _test")
    if inspect(app.state.engine).get_table_names():
        raise ValueError("Test database must be empty")
    Base.metadata.create_all(app.state.engine)
    with Session(app.state.engine) as db:
        genre = Genre(name="Comedy")
        db.add_all(
            [
                Movie(id=i, title=f"Film {i}", year=2000 + i, runtime=90, genres=[genre], rating=7, votes=20)
                for i in (1, 2, 3)
            ]
        )
        db.commit()
    with TestClient(app) as c:
        yield c
    Base.metadata.drop_all(app.state.engine)
    app.state.engine.dispose()


def signup(client, name="alice"):
    data = {"username": name, "password": "example for tests 123!"}
    assert client.post("/api/v1/auth/register", json=data).status_code == 201
    response = client.post("/api/v1/auth/login", json=data)
    assert response.status_code == 200
    return response.json()


def headers(tokens):
    return {"Authorization": "Bearer " + tokens["access_token"]}
