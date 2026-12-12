"""Verify the local Compose stack from the API container without storing test accounts."""

import requests
from prometheus_client.parser import text_string_to_metric_families

from backend.tasks import queue

API = "http://127.0.0.1:8000"


def counts():
    result = {}
    metrics = requests.get(API + "/metrics", timeout=10)
    metrics.raise_for_status()
    for family in text_string_to_metric_families(metrics.text):
        for sample in family.samples:
            if sample.name == "matinee_cache_total" and sample.labels["family"] == "similar":
                result[sample.labels["result"]] = int(sample.value)
    return result


def main():
    def read(path):
        response = requests.get(API + path, timeout=60)
        response.raise_for_status()
        return response.json()

    assert read("/ready")["status"] == "ready"
    assert read("/api/v1/movies/search?query=Toy%20Story")["items"]
    assert read("/api/v1/movies/862")["genres"]
    before = counts()
    for _ in range(10):
        assert read("/api/v1/recommendations/similar/862?limit=6")["items"]
    after = counts()
    changes = {k: after[k] - before.get(k, 0) for k in after}
    assert changes.get("hit", 0) >= 9, changes
    print("Ten similar-film requests", changes)
    task = queue.send_task("matinee.trending")
    task.get(timeout=60)
    print("Celery trending task", task.state)


if __name__ == "__main__":
    main()
