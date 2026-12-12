"""Release a validated image to pre-provisioned ECS services using the AWS CLI."""

import json
import os
import subprocess
import sys


def ecs(*args):
    command = ["aws", "ecs", *args, "--no-cli-pager", "--output", "json"]
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    return json.loads(result.stdout or "{}")


def revision(family: str, image: str) -> str:
    source = ecs("describe-task-definition", "--task-definition", family)["taskDefinition"]
    # Send only writable fields. Keep task runtime configuration and secret references in AWS.
    keys = (
        "family",
        "taskRoleArn",
        "executionRoleArn",
        "networkMode",
        "containerDefinitions",
        "volumes",
        "placementConstraints",
        "requiresCompatibilities",
        "cpu",
        "memory",
        "runtimePlatform",
        "ephemeralStorage",
        "proxyConfiguration",
        "ipcMode",
        "pidMode",
        "inferenceAccelerators",
    )
    spec = {k: source[k] for k in keys if k in source}
    containers = [c for c in spec["containerDefinitions"] if c["name"] == "matinee"]
    if len(containers) != 1:
        raise ValueError(f"Expected one matinee container in {family}")
    containers[0]["image"] = image
    return ecs("register-task-definition", "--cli-input-json", json.dumps(spec))["taskDefinition"][
        "taskDefinitionArn"
    ]


def deploy(image: str):
    cluster = os.environ["ECS_CLUSTER"]
    network = os.environ["ECS_NETWORK"]
    if json.loads(network)["awsvpcConfiguration"].get("assignPublicIp", "DISABLED") != "DISABLED":
        raise ValueError("Run migrations on private subnets")
    migration = revision("matinee-migrate", image)
    run = ecs(
        "run-task",
        "--cluster",
        cluster,
        "--launch-type",
        "FARGATE",
        "--task-definition",
        migration,
        "--network-configuration",
        network,
    )
    if run.get("failures") or not run["tasks"]:
        raise RuntimeError("Could not start migration")
    task = run["tasks"][0]["taskArn"]
    ecs("wait", "tasks-stopped", "--cluster", cluster, "--tasks", task)
    stopped = ecs("describe-tasks", "--cluster", cluster, "--tasks", task)["tasks"][0]
    if not any(c["name"] == "matinee" and c.get("exitCode") == 0 for c in stopped["containers"]):
        raise RuntimeError("Migration failed, services unchanged")
    for service in ("matinee-api", "matinee-worker", "matinee-beat", "matinee-web"):
        arn = revision(service, image)
        ecs("update-service", "--cluster", cluster, "--service", service, "--task-definition", arn)
        ecs("wait", "services-stable", "--cluster", cluster, "--services", service)
        current = ecs("describe-services", "--cluster", cluster, "--services", service)["services"][0]
        if current["taskDefinition"] != arn:
            raise RuntimeError(f"{service} rolled back")


if __name__ == "__main__":
    deploy(sys.argv[1])
