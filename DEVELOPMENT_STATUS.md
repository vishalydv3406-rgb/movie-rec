# Matinée 2.0 engineering log

## Phase 0 • Audit and sequence

The root Streamlit app uses catalog.py to load the movie CSV into a shared read-only resource. It handles archive filtering, pair planning and guest watchlists locally. New guest feedback uses profile_state.py, taste.py and the browser component. The original main.py combines HTTP, TMDB, ML and configuration. It requires a key even for health, eagerly unpickles four assets and serially resolves posters by title. The notebook removes TMDB IDs before fitting, so those rows cannot reliably disambiguate remakes. Other risks include credentialed wildcard CORS, upstream exceptions in responses, duplicate recommendation logic and a third-party API default. There were no migrations, tests or deployment files.

1. Add the application factory, schema, migration and revocable authentication. Retain the root entry points. Keep account traffic on a separately configured trusted backend.
2. Add scoped library operations and preferences. Migrate the catalog by TMDB ID.
3. Build ID-aligned sparse content ranking, collaborative signals and reproducible evaluation.
4. Add bounded planning, cache-aside and worker jobs.
5. Connect the Streamlit account dashboard while preserving guest use.
6. Exercise APIs, isolation, edge cases and concurrent traffic.
7. Package and validate Compose and CI.
8. Provision monitoring files and an AWS deployment path gated on successful checks.

No paid resources are part of the local validation. Each milestone below records the actual evidence and outstanding validation.

## Phases 1–3 • Account, library and ranking

Added SQLAlchemy models, Alembic, an idempotent importer, Argon2 credentials, short-lived access tokens, rotated refresh sessions, owner-scoped shelves and reviews. The SQLite migration and schema comparison passed. Imported and indexed 45,421 distinct archive IDs. Four Pytest tests passed locally, including replay rejection, cross-account access checks, recommendations and ranking. The new sparse index has explicit TMDB IDs. Existing pickle files remain in Git for reference and are never deserialized by the server.

MovieLens evaluation uses a chronological per-user holdout and restricts every method to the same candidate pool. Quality figures measure ranking against historical ratings. They cannot predict satisfaction. The original metadata includes aggregate votes outside individual training windows.

## Phase 4 • Cache, tasks and movie nights

The MovieLens run evaluated 590 users on 9,543 films. See docs/evaluation.json for the exact split, weights and all four methods. Hybrid NDCG@10 was 0.118853. Pure collaborative filtering achieved better recall. No online satisfaction measurement was made.

Added versioned Redis cache entries, per-user and contributor revision checks, Celery jobs, and a constrained planner. Pytest passed 13 tests after fixing a database outage mock that remained active during teardown. The dynamic programme matched exhaustive selection on 35 small cases. Mocked TMDB, fallback on Redis connection errors and idempotent cleanup ran locally. Windows blocked a Locust DLL, so load tests use k6. The local pip-audit scan returned no known vulnerabilities for the installed project dependencies.

## Phases 5–8 • Application and delivery

Signed-in screens use a trusted API independent of the public live-feed URL. Settings, ratings, private reviews, favourites, opt-in history, discovery modes, shelves and plans are integrated. Streamlit AppTest covered search, advanced planner, sign-in, recommendations and sign-out. A clean headless Chrome profile captured archive, personal and planner screenshots.

The expanded local suite passed 16 tests with one upstream Starlette TestClient deprecation warning. Ruff check and format passed. Docker Desktop initially disconnected, then recovered. The PostgreSQL and Redis containers became healthy. The migration, archive import and index job exited successfully. Compose and monitoring YAML validation passed. The optional AWS job is gated off. The release test verifies that a failed migration blocks service updates.

### Remaining verification

Check the full container stack, worker result, Redis metrics, k6 summary and GitHub Actions run. No paid infrastructure was provisioned. Live TMDB delivery and SMTP delivery require credentials. Grafana configuration was checked statically. No production AWS deployment or user satisfaction study has been performed.
