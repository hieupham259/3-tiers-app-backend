# 3-tiers-app-backend

Python REST API for the 3-tiers-app, deployed to AWS ECS Fargate behind the ALB
provisioned by [`../3-tiers-app-infrastructure`](../3-tiers-app-infrastructure).

## Stack

| Layer        | Choice                                        |
|--------------|-----------------------------------------------|
| Runtime      | Python 3.12                                   |
| Web          | FastAPI + Uvicorn (ASGI)                      |
| ORM          | SQLAlchemy 2.x (async) on asyncpg             |
| Migrations   | Alembic (sync, psycopg2)                      |
| Config       | pydantic-settings                             |
| Logging      | structlog (JSON to stdout, CloudWatch-ready)  |
| AWS SDK      | boto3 (optional, for SSM parameter reads)     |
| Tests        | pytest + pytest-asyncio + httpx               |
| Lint/format  | ruff                                          |
| Type-check   | mypy (strict)                                 |
| Container    | Distroless-ish python:3.12-slim, non-root     |

## Contract with the infrastructure repo

The ECS task definition produced by
`modules/ecs-service` in the infra repo expects:

- The container listens on **port 8080**.
- `GET /health` returns 2xx (used by both the container-level `curl` healthcheck
  and the ALB target group's default health-check path).
- Environment variables, injected by the task definition:
  - `NODE_ENV` - the environment label (`development` / `production`). The app
    also accepts `ENVIRONMENT` for non-ECS contexts.
  - `DB_HOST` - RDS endpoint in `host:port` format.
  - `DB_CREDENTIALS` - JSON string sourced from Secrets Manager
    (`arn:aws:secretsmanager:...:secret:/3-tiers-app/<env>/rds/credentials-*`)
    with shape:
    ```json
    {"username":"app_admin","password":"...","dbname":"appdb","port":5432}
    ```
- The task role (`3-tiers-app-<env>-task`) has `ssm:Get*` on
  `arn:aws:ssm:*:*:parameter/3-tiers-app/<env>/*`, so app code can fetch
  non-sensitive runtime config from SSM Parameter Store under that prefix.

## Project layout

```
3-tiers-app-backend/
|-- app/
|   |-- main.py                # FastAPI app entry + exception handlers
|   |-- config.py              # Settings (parses DB_CREDENTIALS JSON, builds DSNs)
|   |-- database.py            # async SQLAlchemy engine + session factory + Base
|   |-- core/logging.py        # structlog JSON setup
|   |-- api/
|   |   |-- deps.py            # DI: session dependency
|   |   |-- health.py          # /health, /ready
|   |   `-- v1/items.py        # CRUD example domain
|   |-- models/item.py         # ORM model
|   `-- schemas/item.py        # Pydantic schemas
|-- alembic/                   # DB migrations
|   |-- env.py
|   |-- script.py.mako
|   `-- versions/
|       `-- 0001_initial.py
|-- tests/
|   |-- conftest.py            # httpx AsyncClient + in-memory aiosqlite engine
|   |-- test_health.py
|   `-- test_items.py
|-- alembic.ini
|-- pyproject.toml
|-- Dockerfile                 # Multi-stage, non-root, includes curl for ECS healthcheck
|-- docker-compose.yml         # Postgres + API for local dev
|-- Makefile                   # make dev / make test / make migrate / ...
|-- .env.example
|-- .dockerignore
`-- .gitignore
```

## Local development

### Option A - Docker (no Python install on the host required)

```sh
docker compose up --build
```

This builds the production image, starts Postgres, runs `alembic upgrade head`
inside the API container, then starts uvicorn on `http://localhost:8080`.

```sh
curl http://localhost:8080/health
curl http://localhost:8080/ready
curl -X POST http://localhost:8080/api/v1/items \
  -H 'Content-Type: application/json' \
  -d '{"name":"hello","description":"world"}'
curl http://localhost:8080/api/v1/items
```

OpenAPI / Swagger UI: <http://localhost:8080/docs>.

### Option B - Native Python (you manage your own venv)

The project does not auto-install Python packages on your machine. Install in
the virtualenv of your choice (`python -m venv .venv`, `uv venv`, `pyenv`, etc.)
when you are ready:

```sh
python -m venv .venv
source .venv/bin/activate            # PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

Bring up Postgres in a container:

```sh
docker compose up postgres -d
```

Copy `.env.example` to `.env`, then:

```sh
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8080
```

## Migrations

```sh
# Apply migrations to the configured DATABASE.
alembic upgrade head

# Create a new migration after editing app/models/*.
alembic revision --autogenerate -m "add users table"

# Roll back one step.
alembic downgrade -1
```

The `app/models/__init__.py` re-exports every model so Alembic's
`--autogenerate` sees them via `Base.metadata`.

## Tests

```sh
pytest
```

Tests use an in-memory aiosqlite database wired up in `tests/conftest.py`.
They do not need Docker or a running Postgres.

## Lint and type-check

```sh
ruff check .
ruff format .
mypy app
```

## Deploying to ECS Fargate

The infra repo already provisions ECR, ECS cluster, ECS service, ALB,
target group, RDS, Secrets Manager, IAM roles and CloudWatch log group.
This repo only needs to build an image and push it to ECR, then register a new
task definition pointing at the new image and update the ECS service. Sample
GitHub Actions outline (not wired up yet - this repo is currently scaffold
only):

1. OIDC-assume the app deploy role (provisioned by the infra repo's
   `bootstrap/03-github-oidc-roles.yaml`).
2. `docker buildx build --push --tag <ecr-repo>:<git-sha> .`
3. `aws ecs register-task-definition ...` (re-use the latest revision, swap the
   image to `<ecr-repo>:<git-sha>`).
4. `aws ecs update-service ... --task-definition <new-revision>`.
5. Optionally run `alembic upgrade head` from a one-shot task (or a CodeBuild
   job, or a sidecar) before flipping the service. Migrations must run before
   the new container code, never against an old container code path.

The Terraform `ecs_task_definition` resource sets
`lifecycle.ignore_changes = [container_definitions]`, so Terraform will not
fight the deploy pipeline over image tag drift.

### Initial seed of the Secrets Manager value

The Terraform module owns the secret's metadata, but the CI/CD pipeline injects
the value (see
`../3-tiers-app-infrastructure/notes/plans/2026-05-18-fix-secret-version-refresh-bomb/S03-cicd-inject-secret-value.md`).
The shape the app expects is exactly the one that pipeline writes:

```json
{"username":"app_admin","password":"<secret>","dbname":"appdb","port":5432}
```

If you change the field names, update `app/config.DBCredentials` accordingly.

## Notes

- The app reads `NODE_ENV` first, falling back to `ENVIRONMENT`. The
  infra-managed ECS task definition currently emits `NODE_ENV` (historical
  naming from a Node.js draft); keeping support for both means future-you can
  rename without an outage.
- `DB_CREDENTIALS` is treated as a single env var because that is exactly how
  ECS injects it - the `secrets` block in the task definition resolves the
  whole secret string into one variable, not into individual keys.
- Logs are JSON in every environment so CloudWatch Logs Insights queries work
  without per-environment formatter switches.
