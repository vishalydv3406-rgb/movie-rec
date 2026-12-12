import json

import pytest
import yaml

from scripts import deploy


def test_migration_failure_stops_deployment(monkeypatch):
    calls = []

    def mock(command, *args):
        calls.append(command)
        if command == "run-task":
            return {"tasks": [{"taskArn": "test"}]}
        if command == "describe-tasks":
            return {"tasks": [{"containers": [{"name": "matinee", "exitCode": 5}]}]}
        return {}

    monkeypatch.setattr(deploy, "ecs", mock)
    monkeypatch.setattr(deploy, "revision", lambda *args: "arn")
    monkeypatch.setenv("ECS_CLUSTER", "test")
    monkeypatch.setenv("ECS_NETWORK", json.dumps({"awsvpcConfiguration": {}}))
    with pytest.raises(RuntimeError, match="Migration failed"):
        deploy.deploy("test")
    assert "update-service" not in calls


def test_provisioning():
    from pathlib import Path

    panels = json.loads(Path("monitoring/grafana/dashboard.json").read_text(encoding="utf-8"))["panels"]
    assert len(panels) == 8
    for path in [
        *Path("monitoring").rglob("*.y*ml"),
        Path("docker-compose.yml"),
        Path(".github/workflows/validate.yml"),
    ]:
        assert yaml.safe_load(path.read_text(encoding="utf-8"))
