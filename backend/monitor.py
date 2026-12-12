"""Aggregate telemetry. Never label metrics with account IDs, titles or search terms."""

import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from redis import RedisError

from . import cache
from .auth import administrator

router = APIRouter(tags=["operations"])
requests = Counter("matinee_requests", "API requests", ["route", "status"])
latency = Histogram("matinee_latency_seconds", "API duration", ["route"])
generation = Histogram("matinee_generation_seconds", "Recommendation compute time")
connections = Gauge("matinee_db_checked_out", "Pool connections currently in use")
tasks = Gauge("matinee_jobs", "Worker outcomes since Redis initialization", ["result"])
quality = Gauge("matinee_offline_ndcg", "Offline NDCG at report K", ["model"])
report = Path(__file__).resolve().parents[1] / "docs/evaluation.json"


@router.get("/api/v1/admin/recommendation-evaluation", dependencies=[Depends(administrator)])
def evaluation() -> dict:
    if not report.is_file():
        raise HTTPException(404, "Run offline evaluation first")
    return json.loads(report.read_text())


@router.get("/api/v1/admin/metrics", dependencies=[Depends(administrator)])
def summary(request: Request) -> dict:
    counts = {}
    for metric in cache.events.collect():
        for sample in metric.samples:
            if sample.name.endswith("_total"):
                counts.setdefault(sample.labels["family"], {})[sample.labels["result"]] = int(sample.value)
    return {"cache": counts, "db_checked_out": request.app.state.engine.pool.checkedout()}


@router.get("/metrics", include_in_schema=False)
def metrics(request: Request):
    connections.set(request.app.state.engine.pool.checkedout())
    if report.is_file():
        for model, measures in evaluation()["models"].items():
            quality.labels(model).set(measures["ndcg"])
    try:
        store = cache.client()
        if store is not None:
            counts = store.hgetall("matinee:v2:jobs")
            for state in ("success", "failure", "retry"):
                tasks.labels(state).set(int(counts.get(state, 0)))
    except (RedisError, ValueError, OSError):
        pass
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})
