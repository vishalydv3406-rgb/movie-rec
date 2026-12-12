# Operations and deployment

## Local operations

Compose creates random keys on a private volume. Application processes use UID 10001. PostgreSQL and Redis are internal services. Only the API and Streamlit ports bind to loopback. Keep Redis private because it carries task messages. Use a dedicated Redis namespace or installation per environment. Schedule database and key backups together.

Run `docker compose ps -a` and `docker compose logs --tail=50 migrate` when startup is slow. The importer upserts in batches of 500 within one transaction. Re-running the bootstrap restores bundled metadata, including any fields refreshed by the live job. Keep exactly one beat scheduler. PostgreSQL is required for the Compose stack. The API can continue uncached if Redis fails after startup.

| Component | Behaviour |
| --- | --- |
| Live feeds | Cache successful search responses for five minutes, feeds and discovery for 15 minutes and details for an hour |
| Similarity | Cache for one hour by model version, film and limit |
| Personalized | Cache for five minutes keyed by account, revision, contributor revisions, weights, model version and limit. Changes to contribution and personal feedback invalidate the corresponding key |
| Worker | Warm up to 50 active accounts every four minutes, refresh trending every ten minutes and popular-film metadata every six hours. Refresh the index weekly. Purge expired sessions and old recommendation logs daily |
| Retries | Transient task errors get up to three retries with exponential backoff and jitter. Soft and hard time limits are 840 and 900 seconds. Redis tracks job states for one day |
| Email | A daily operator report is disabled unless SMTP is configured. A daily Redis reservation prevents repeat attempts after ambiguous SMTP delivery. No private reviews or identities are included |

Use `docker compose exec worker celery -A backend.tasks:queue inspect ping` for worker connectivity. Inspect a submitted job with `celery -A backend.tasks:queue result <task-id>`. The same Redis instance serves broker, results and cache locally. Separate broker traffic and use a non-evicting broker in production.

For dashboards, set a unique `GRAFANA_PASSWORD` locally, then run the following.

```bash
docker compose -f docker-compose.yml -f monitoring/compose.yml up -d
```

Open [Grafana](http://127.0.0.1:3000) as admin or [Prometheus](http://127.0.0.1:9090). Check the Matinée dashboard for endpoint latency, requests, server errors, database pool use, cache ratio, Celery outcomes, ranking time and offline NDCG. An idle counter can be empty until observed. Scrape each API process independently. The report’s NDCG is a static offline measurement. Monitor service health and real-world engagement separately. Restrict internal metrics at the reverse proxy.

## Optional AWS release

No AWS infrastructure is created by the local setup. The release job requires previously provisioned resources, a protected production environment and explicit enablement. Review regional costs before provisioning. Fargate, load balancing, NAT traffic, log ingestion, RDS, Redis and backups can all incur ongoing charges. A local Compose demonstration avoids those charges.

1. Publish the validated image to a private ECR repository through [GitHub OIDC](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws). Limit role trust to the repository’s production environment and audience sts.amazonaws.com. Grant the release role ECR push, ECS task registration, describe, run and update permissions, with PassRole restricted to the application and execution roles.
2. Create private Fargate services named `matinee-api`, `matinee-web`, `matinee-worker` and `matinee-beat`, plus a one-shot `matinee-migrate` task family. Each service uses its own matching task family with one application container named `matinee`. Use the commands from Compose. Set beat desired count to one with no overlapping scheduler deployments. Use the ECS deployment circuit breaker and CloudWatch alarms. Health checks use API `/ready`, web `/_stcore/health` and worker ping.
3. Put web behind an HTTPS ALB with an ACM certificate. Forward WebSockets and enable session affinity for multiple Streamlit tasks. Limit web ingress to the ALB security group on 8501. Expose the API on 8000 only to web, internal monitoring and explicitly trusted clients. Configure internal DNS for both Streamlit API URLs. Restrict PostgreSQL 5432 and Redis 6379 to the task groups that need them. Use private subnets and controlled egress to TMDB and required AWS services.
4. Use encrypted RDS PostgreSQL with TLS verification, automated backups and restore tests. Use TLS and authentication on ElastiCache with a verified CA and Redis URL appropriate for Celery. Store connection strings, JWT signing secret, TMDB and SMTP credentials in Secrets Manager. Pass only secret references in task definitions. The [execution role](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_execution_IAM_role.html) needs image pull, log write, scoped GetSecretValue and any necessary KMS decrypt access. The application task role needs no AWS API permissions unless optional artifact storage is enabled.
5. Mount the same writable EFS model directory on API, worker and migration tasks, with UID 10001. A versioned S3 snapshot with an explicit download and publish step is an alternative for immutable releases. That transfer step is not implemented. Set `APP_ENV=production`, `MODEL_DIR`, `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET` and internal service URLs. Configure awslogs with retention per task family. Restrict and redact production logs. Disable Uvicorn access logs to keep query text out of CloudWatch.
6. Use a dedicated migration task running `alembic upgrade head`. For the first deployment include `python -m backend.importer` and `python -m backend.ml` after migration. Verify the bundled snapshot and index before switching traffic. Use backward-compatible schema expansion while the previous revision runs. Keep a pre-release snapshot and previous task definition ARNs for rollback.
7. Configure GitHub secret `AWS_DEPLOY_ROLE` and variables `AWS_REGION`, `ECR_REPOSITORY`, `ECS_CLUSTER` and `ECS_NETWORK`. The network value is a JSON awsvpcConfiguration object with private subnet IDs, security groups and assignPublicIp set to DISABLED. Set the repository variable `ENABLE_AWS_DEPLOY` to true only after approval. The main-branch workflow runs lint, tests, migration drift, package audit and Compose validation before loading the validated image and calling [the release script](../scripts/deploy.py).
8. The script waits for the [migration task](https://docs.aws.amazon.com/cli/latest/reference/ecs/run-task.html) to exit successfully, then updates each service and checks the active task definition. On a failure inspect CloudWatch logs, restore earlier service revisions if necessary and assess schema compatibility before any database rollback. A failed release can leave some services updated. Database rollback is deliberately manual.
