"""Argon2 credentials and short-lived access tokens backed by revocable sessions."""

import hashlib
import secrets
from uuid import uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db import Login, Preference, User, now, session

router = APIRouter(prefix="/auth", tags=["authentication"])
hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_urlsafe())
bearer = HTTPBearer(auto_error=False)


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(Payload):
    username: str = Field(pattern=r"^[a-zA-Z0-9_.-]{3,40}$")
    password: SecretStr = Field(min_length=12, max_length=128)

    @field_validator("password")
    @classmethod
    def password_strength(cls, value):
        raw = value.get_secret_value()
        if len(raw.strip()) < 12 or len(set(raw)) < 5:
            raise ValueError("Choose a longer, more varied password")
        return value


class Refresh(Payload):
    refresh_token: SecretStr = Field(min_length=32, max_length=128)


class Tokens(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = 900


def digest(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def denied():
    return HTTPException(401, "Authentication required or expired", headers={"WWW-Authenticate": "Bearer"})


def issue(request: Request, login: Login, raw: str) -> Tokens:
    stamp = now()
    if not request.app.state.secret:
        access = secrets.token_urlsafe(48)
        login.access_hash = digest(access)
        login.access_expires = stamp + 900
        return Tokens(access_token=access, refresh_token=raw)
    login.access_hash = login.access_expires = None
    claims = {
        "sub": str(login.user_id),
        "sid": login.id,
        "iat": stamp,
        "exp": stamp + 900,
        "iss": "matinee",
        "aud": "matinee-api",
        "jti": str(uuid4()),
    }
    return Tokens(
        access_token=jwt.encode(claims, request.app.state.secret, algorithm="HS256"), refresh_token=raw
    )


def current_user(
    request: Request,
    auth: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(session),
) -> User:
    if not auth and request.headers.get("x-matinee") == "browser" and request.cookies.get("matinee_access"):
        auth = HTTPAuthorizationCredentials(scheme="Bearer", credentials=request.cookies["matinee_access"])
    if not auth:
        raise denied()
    if not request.app.state.secret:
        stamp = now()
        row = db.execute(
            select(User, Login.id)
            .join(Login)
            .where(
                Login.access_hash == digest(auth.credentials),
                Login.access_expires > stamp,
                Login.expires > stamp,
            )
        ).first()
        if not row:
            raise denied()
        request.state.sid = row[1]
        return row[0]
    try:
        claims = jwt.decode(
            auth.credentials,
            request.app.state.secret,
            algorithms=["HS256"],
            issuer="matinee",
            audience="matinee-api",
            options={"require": ["exp", "iat", "sub", "sid", "jti"]},
        )
        uid = int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise denied() from None
    user = db.scalar(
        select(User).join(Login).where(User.id == uid, Login.id == claims["sid"], Login.expires > now())
    )
    if not user:
        raise denied()
    request.state.sid = claims["sid"]
    return user


def administrator(user: User = Depends(current_user)) -> User:
    if not user.admin:
        raise HTTPException(403, "Administrator role required")
    return user


@router.post("/register", status_code=201)
def register(data: Credentials, db: Session = Depends(session)) -> dict:
    user = User(
        username=data.username.lower(),
        display_name=data.username,
        password_hash=hasher.hash(data.password.get_secret_value()),
    )
    try:
        db.add(user)
        db.flush()
        db.add(Preference(user_id=user.id))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Username unavailable") from None
    return {"id": user.id, "username": user.username}


@router.post("/login")
def login(data: Credentials, request: Request, db: Session = Depends(session)) -> Tokens:
    user = db.scalar(select(User).where(User.username == data.username.lower()))
    try:
        hasher.verify(user.password_hash if user else dummy, data.password.get_secret_value())
    except VerificationError:
        raise denied() from None
    if not user:
        raise denied()
    return create_session(user, request, db)


def create_session(user: User, request: Request, db: Session) -> Tokens:
    raw = secrets.token_urlsafe(48)
    row = Login(user_id=user.id, id=str(uuid4()), refresh_hash=digest(raw), expires=now() + 30 * 86400)
    db.add(row)
    tokens = issue(request, row, raw)
    db.commit()
    return tokens


@router.post("/refresh")
def rotate(data: Refresh, request: Request, db: Session = Depends(session)) -> Tokens:
    new_token = secrets.token_urlsafe(48)
    row = db.scalar(
        update(Login)
        .where(Login.refresh_hash == digest(data.refresh_token.get_secret_value()), Login.expires > now())
        .values(refresh_hash=digest(new_token))
        .returning(Login)
    )
    if not row:
        raise denied()
    tokens = issue(request, row, new_token)
    db.commit()
    return tokens


@router.post("/logout")
def logout(request: Request, user: User = Depends(current_user), db: Session = Depends(session)) -> dict:
    db.query(Login).filter_by(id=request.state.sid, user_id=user.id).delete()
    db.commit()
    return {"logged_out": True}
