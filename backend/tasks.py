"""Celery jobs for archive maintenance, cache warming and operator notifications."""

import asyncio
import json
import logging
import os
import smtplib
import ssl
from datetime import date
from email.message import EmailMessage

from celery import Celery, signals
from celery.schedules import crontab
from dotenv import load_dotenv
from fastapi import HTTPException
from redis import RedisError
from sqlalchemy import delete, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from . import cache, live, ml
from .db import Login, Movie, RecommendationLog, User, database_url, make_engine, now
from .importer import populate
from .recommend import generate

load_dotenv()
broker = os.getenv("REDIS_URL") or "redis://localhost:6379/0"
queue = Celery("matinee", broker=broker, backend=broker)
queue.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    result_expires=86400,
    task_time_limit=900,
    task_soft_time_limit=840,
    worker_prefetch_multiplier=1,
    timezone="UTC",
    beat_schedule={
        "trending": {"task": "matinee.trending", "schedule": 600},
        "sync": {"task": "matinee.sync", "schedule": crontab(minute=12, hour="*/6")},
        "cleanup": {"task": "matinee.cleanup", "schedule": crontab(minute=0, hour=1)},
        "refresh-index": {"task": "matinee.train", "schedule": crontab(day_of_week=0, hour=3, minute=30)},
        "warm": {"task": "matinee.warm", "schedule": 240},
        "digest": {"task": "matinee.digest", "schedule": crontab(hour=6, minute=0)},
    },
)
logger = logging.getLogger(__name__)


def job(name):
    return queue.task(
        name="matinee." + name,
        autoretry_for=(OperationalError, HTTPException, RedisError, OSError),
        retry_backoff=True,
        retry_jitter=True,
        max_retries=3,
    )


@signals.task_postrun.connect
def record(sender=None, state=None, task_id=None, **kwargs):
    if state not in {"SUCCESS", "FAILURE", "RETRY"}:
        return
    logger.info(json.dumps({"task": sender.name, "id": task_id, "state": state}))
    try:
        store = cache.client()
        if store is not None:
            store.hincrby("matinee:v2:jobs", state.lower())
    except (RedisError, OSError, ValueError):
        pass


@job("preprocess")
def preprocess():
    return populate()


@job("train")
def train():
    return ml.train()


@job("trending")
def trending():
    if not os.getenv("TMDB_API_KEY"):
        return {"skipped": "TMDB disabled"}
    data = asyncio.run(live.tmdb_get("/trending/movie/day", {"language": "en-US"}, refresh=True))
    return len(data.get("results", []))


@job("sync")
def sync():
    """Refresh metadata for existing archive films in the live popular feed."""
    if not os.getenv("TMDB_API_KEY"):
        return {"skipped": "TMDB disabled"}
    data = asyncio.run(live.tmdb_get("/movie/popular", {"language": "en-US", "page": 1}, refresh=True))
    count = 0
    with Session(make_engine(database_url())) as db, db.begin():
        for row in data.get("results", []):
            if row.get("id") and row.get("poster_path") and row.get("overview"):
                count += db.execute(
                    update(Movie)
                    .where(Movie.id == row["id"])
                    .values(overview=row["overview"], poster=live.make_img_url(row["poster_path"]))
                ).rowcount
    return count


@job("warm")
def warm():
    if cache.client() is None:
        return 0
    with Session(make_engine(database_url())) as db:
        active = select(Login.user_id).where(Login.expires > now()).distinct()
        users = db.scalars(select(User).where(User.id.in_(active)).order_by(User.id).limit(50)).all()
        for user in users:
            generate(db, user, 9)
        return len(users)


@job("cleanup")
def cleanup():
    with Session(make_engine(database_url())) as db, db.begin():
        tokens = db.execute(delete(Login).where(Login.expires <= now()))
        logs = db.execute(delete(RecommendationLog).where(RecommendationLog.created < now() - 30 * 86400))
        return {"sessions": tokens.rowcount, "logs": logs.rowcount}


@job("digest")
def digest():
    """Optional once-daily operator message. Keep a reservation on ambiguous delivery."""
    address = os.getenv("NOTIFY_ADDRESS")
    host = os.getenv("SMTP_HOST")
    store = cache.client()
    if not address or not host or store is None:
        return "disabled"
    message = EmailMessage()
    message["From"] = os.environ["SMTP_FROM"]
    message["To"] = address
    message["Subject"] = "Vishal Rangmanch daily processing report"
    message.set_content("Cumulative task counts\n" + json.dumps(store.hgetall("matinee:v2:jobs")))
    with smtplib.SMTP_SSL(host, 465, timeout=10, context=ssl.create_default_context()) as smtp:
        smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        if not store.set(cache.key("digest", str(date.today())), 1, nx=True, ex=172800):
            return "already attempted"
        smtp.send_message(message)
    return "sent"
