import jwt
from sqlalchemy.orm import Session

from backend.db import User

from .conftest import headers, signup

AUTH = "/api/v1/auth/"


def test_security(client):
    assert client.get("/ready").status_code == 200
    bad = client.post(AUTH + "register", json={"username": "eve", "password": "bad"})
    assert bad.status_code == 422 and "bad" not in bad.text
    token = signup(client)
    with Session(client.app.state.engine) as db:
        user = db.get(User, 1)
        assert user.password_hash.startswith("$argon2id") and not user.admin
    assert client.post(AUTH + "logout", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    old = {"refresh_token": token["refresh_token"]}
    fresh = client.post(AUTH + "refresh", json=old).json()
    assert fresh["refresh_token"] != old["refresh_token"]
    assert client.post(AUTH + "refresh", json=old).status_code == 401
    claims = jwt.decode(fresh["access_token"], options={"verify_signature": False})
    expired = jwt.encode({**claims, "exp": 1}, client.app.state.secret, algorithm="HS256")
    assert client.post(AUTH + "logout", headers={"Authorization": "Bearer " + expired}).status_code == 401
    assert client.post(AUTH + "logout", headers=headers(fresh)).status_code == 200
    assert client.post(AUTH + "logout", headers=headers(token)).status_code == 401
    assert client.post(AUTH + "refresh", json={"refresh_token": fresh["refresh_token"]}).status_code == 401
