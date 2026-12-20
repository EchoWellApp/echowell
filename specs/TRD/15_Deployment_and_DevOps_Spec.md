# 15 Deployment and DevOps Specification

Document ID: ECHOWELL-TRD-15 · Version 0.18 (draft for review) · Date: 18 October 2026, revised 12 November 2026 · Owner: Team 2 · Status: Draft

> **Deployment status (12 November 2026, TRD 24 D-180).** The interim deployment on Netlify, Render and Neon has been completed by the team and is functioning, as the algorithm lead recorded in the checkpoint 9 review (GitHub PR #32). There is no separate Block 4 deployment PR. The remaining verification items of `specs/backlog/DEPLOYMENT_CHECKLIST.md` (hosted smoke tests DEP-080/DEP-081, backups and restore drill, rollback rehearsal, demo acceptance, uptime) are carried out as Block 5 validation activities, and their evidence is written into the last column then.
> The GitHub repository variables with the hosted URLs (`STAGING_API_BASE_URL`, `STAGING_FRONTEND_URL`, `PRODUCTION_API_BASE_URL`, `PRODUCTION_FRONTEND_URL`) are not set yet. Until they are, `deploy-staging.yml` stops at "Wait for staging" and `uptime.yml` skips its checks; setting them changes no deployment.

## 1. Purpose

This document specifies how EchoWell is built, configured, deployed, migrated, seeded, verified, backed up and
rolled back in its three environments: **local**, **staging** and **production**. Per the owner decision of
18 Oct 2026 (D-OWNER-3), **AWS is the target production platform** (Amplify, App Runner, RDS PostgreSQL with KMS
encryption, Secrets Manager, CloudWatch, under an AWS Business Associate Addendum), and **Netlify + Render + Neon is
the current interim platform** (the backend host is Render instead of Railway since TRD 24 D-153) used until the AWS budget is approved (OQ-07). Both are specified here: §4.1–4.15
describe the current interim stack, §4.16 the AWS target. The interim stack holds synthetic and test data only;
EchoWell goes live with real resident data only on AWS after budget approval (D-OWNER-4; OQ-23 closed; RSK-14). It turns the hosting decision in
the Deployment Architecture (SRC-01) into step-by-step procedures that an engineer or AI coding agent can follow
without further clarification, and it defines the deployment configuration files that Phase 14A (SRC-17) must
generate (`netlify.toml`, `render.yaml`, Dockerfiles, `docker-compose.yml`, environment templates) and the
procedures Phase 14B must execute.

## 2. Scope

**In scope**

- Local development stack with Docker Compose (PostgreSQL 16, FastAPI backend, Next.js frontend).
- Current interim staging and production on Netlify (frontend), Render (backend + analytics engine, nightly cron job) and Neon (PostgreSQL 16).
- Target AWS production (Amplify, App Runner, RDS PostgreSQL 16 + KMS, Secrets Manager, CloudWatch, BAA) and the cut-over procedure.
- Data-sensitivity rules: live feature data is treated as potentially PHI-derived (encryption in transit and at rest).
- Database migrations on deploy (Alembic), seeding rules, bootstrap of the first admin user.
- Post-deploy smoke tests, rollback, backups and restore (Neon point-in-time restore; RDS automated backups on AWS).
- Cost and free-tier constraints, demo fallback to a local server (RSK-12).

**Out of scope**

- CI workflow content (TRD 16), logging and alerting design (TRD 17), every environment variable definition
  (TRD 21), vendor plan details (TRD 22), security controls beyond deployment hardening (TRD 12).
- Team 1 device provisioning, wake word, feature extraction and transport (interface only, ASM-05).
- Custom domain names (no UND domain decision exists; OQ-07). Platform default domains are used.

## 3. References

| ID | Reference |
|---|---|
| SRC-01 | specs/architecture/Deployment_Architecture.md (hosting decision; GitHub → Netlify, GitHub → Render; Neon or Render Postgres; future AWS) |
| SRC-02 | Daily data storage and processing flowcharts (raw store immutable; every other table can be rebuilt) |
| SRC-03 / SRC-05 | Pipeline test workbook and input CSV v0.1 (the `test_v0_1` seed) |
| SRC-15 / SRC-16 | Meeting agenda 17 Oct 2026 (demo goal) and Gantt plan (presentations 1 Dec and 8 Dec 2026) |
| SRC-17 | specs/prompts/Implement_Feature_Batches.md, Phases 14A and 14B |
| D-OWNER-3 | Owner decision 18 Oct 2026: AWS is the target production platform; Netlify + Railway + Neon is the current interim stack; interim stack holds synthetic/test data only (RSK-14). Backend host amended to Render by TRD 24 D-153 (4 Nov 2026) |
| D-OWNER-4 | Owner decision 18 Oct 2026: OQ-23 closed — no real resident data on the interim stack; go-live only on AWS after budget approval |
| TRD 01 | System Architecture |
| TRD 06 / TRD 20 | Database design / PostgreSQL schema (Alembic is source of truth; DB roles) |
| TRD 12 | Security and Authentication (secrets, DB roles, HTTPS) |
| TRD 14 | Test Data and Validation (content of the `test_v0_1` seed) |
| TRD 16 | CI/CD Pipeline (workflows that call the procedures below) |
| TRD 17 | Logging, Monitoring and Error Handling (health check, uptime check) |
| TRD 21 | Environment Configuration (variable names, validation, templates) |
| TRD 22 | Third-Party Services and Hosting (plans, regions, limits, account ownership) |
| D-153 | TRD 24 D-153 (checkpoint 7 review, GitHub PR #28, Q-13): the interim backend host is Render (web service from `backend/Dockerfile`, auto-deploy from `main`, cron job for the nightly run) instead of Railway |

## 4. Requirements

### 4.1 Environment topology

```mermaid
flowchart LR
  subgraph GH[GitHub EchoWellApp/echowell]
    PR[short-lived feature branches / PRs]
    M[main branch]
    REL[deploy-production.yml<br/>manual release vX.Y.Z]
  end
  subgraph Local[Local - docker compose]
    LDB[(postgres:16-alpine :5432)]
    LBE[backend uvicorn :8000]
    LFE[frontend next dev :3000]
    LFE --> LBE --> LDB
  end
  subgraph Staging
    NS[Netlify site echowell-cwfg.netlify.app]
    RS[Render env staging / web service echowell-api]
    DS[(Neon database branch staging)]
    NS --> RS --> DS
  end
  subgraph Production
    NP[Netlify production echowell-prod.netlify.app]
    RP[Render env production / web service echowell-backend-production]
    DP[(Neon database branch main)]
    NP --> RP --> DP
  end
  PR -- deploy preview --> NS
  PR -- reviewed PR merged --> M
  M -- auto deploy on every merge --> NS
  M -- auto deploy after CI --> RS
  M -- chosen commit, approved run --> REL
  REL -- Netlify CLI publish --> NP
  REL -- Render API deploy of the released commit --> RP
  Device[Team 1 device / CSV upload] -- HTTPS X-API-Key --> RP
```

| Aspect | local | staging | production |
|---|---|---|---|
| Git source | working tree | `main` (every merge, automatic) | a `main` commit chosen for a release (`deploy-production.yml`, manual, approved, tagged `vX.Y.Z`) |
| Frontend | `next dev` on :3000 (container) | Netlify site `echowell-cwfg` (production branch `main`, auto-publish) + deploy previews of PRs | Netlify site `echowell-prod` (builds stopped; published only by `deploy-production.yml`) |
| Backend | uvicorn :8000 with `--reload` (container) | Render project `echowell`, environment `staging`, web service `echowell-api` + cron job `echowell-nightly-staging` (branch `main`, auto-deploy "On commit") | Render project `echowell`, environment `production`, web service `echowell-backend-production` + cron job `echowell-nightly-production` (auto-deploy off; deployed only by `deploy-production.yml`) |
| Database | `postgres:16-alpine` container, volume `pgdata` | Neon project `echowell`, database branch `staging` | Neon project `echowell`, database branch `main` |
| APP_ENV | `local` | `staging` | `production` |
| PIPELINE_PROFILE | `test_v0_1` | `test_v0_1` | `production` |
| Seed data | `test_v0_1` allowed | `test_v0_1` allowed | never |
| Data | synthetic only | synthetic only (`test_v0_1` seed; fixed PIPELINE_AS_OF, so no live demo check-ins, D-59) | interim stack: synthetic and team test check-ins only, including the live demo check-ins of `T`-prefixed demo study IDs (DEP-008, DEP-093, D-OWNER-4); AWS target (go-live): live study feature data (study IDs only, no audio) |

| ID | Requirement | Priority | Trace | Verification |
|---|---|---|---|---|
| DEP-001 | The system shall be deployable to exactly three named environments: `local`, `staging`, `production`, identified at runtime by APP_ENV. | Must | BR-17, SRC-01, TRD 21 | Inspection |
| DEP-002 | The production frontend shall be published to the Netlify production site `echowell-prod` only by a manual run of the release workflow `deploy-production.yml` (§4.10, TRD 16 §4.5) for a chosen `main` commit; the production site's builds are stopped, so no push or merge builds or publishes it (TRD 24 D-99). | Must | BR-17, SRC-01, D-99 | Demo |
| DEP-003 | The production backend (FastAPI with the `analytics/` package) and its nightly cron job shall be deployed to the Render `production` environment only by `deploy-production.yml` (a Render API deploy of the released `main` commit, `commitId` = released SHA); auto-deploy is off for both production services (D-99, D-153). | Must | BR-17, SRC-01, D-99 | Demo |
| DEP-004 | Every merge to `main` shall deploy staging automatically: the Netlify staging site `echowell-cwfg` (production branch `main`) and the Render `staging` environment (branch `main`, auto-deploy "On commit") through the platform GitHub integrations. There is no `staging` Git branch; the repository has only `main` and short-lived feature branches (TRD 18 §4.2, D-99). | Must | BR-17, contract §13, D-99 | Demo |
| DEP-005 | Production shall use the Neon project `echowell` default database branch `main`; staging shall use the Neon child database branch `staging` of the same project (Neon database branches, not Git branches); no environment shall share a database with another. | Must | BR-16, SRC-01 | Inspection |
| DEP-006 | Each environment shall have its own JWT_SECRET, its own API keys and its own user accounts; a credential issued in one environment shall be rejected in every other environment. | Must | BR-16, TRD 12 | Test |
| DEP-007 | Production shall contain no synthetic seed data from `test_v0_1`; staging and local shall contain only synthetic data and shall never contain study data. | Must | BR-16, SRC-03 | Inspection |
| DEP-008 | No real resident data shall ever be ingested into or stored on the interim Netlify/Render/Neon stack (local, staging or interim production); only synthetic data and test check-ins recorded by team members under demo study IDs (prefix `T`, e.g. `T01`) are allowed. | Must | BR-16, D-OWNER-3, D-OWNER-4, RSK-14 | Inspection |
| DEP-118 | EchoWell shall go live (first real resident data accepted) only on the AWS target platform (§4.16), after AWS budget approval and completion of DEP-112 to DEP-114 and DEP-117. | Must | D-OWNER-3, D-OWNER-4, OQ-07 | Inspection |
| DEP-009 | Live resident feature data shall be treated as potentially PHI-derived: every hop shall use TLS 1.2 or higher (browser → Netlify/Amplify, browser/device → Render/App Runner, backend → PostgreSQL with `sslmode=require`), and all database storage, backups and snapshots shall be encrypted at rest (provider-managed encryption on Neon, or Render Postgres if DEP-035 applies; KMS customer-managed key on AWS). | Must | BR-16, D-OWNER-3, TRD 12 | Inspection |

### 4.2 Local environment (Docker Compose)

| ID | Requirement | Priority | Trace | Verification |
|---|---|---|---|---|
| DEP-010 | `docker-compose.yml` at the repository root shall define services `db` (image `postgres:16-alpine`), `backend` (built from `backend/Dockerfile`, port 8000) and `frontend` (Node 20, `next dev`, port 3000). | Must | SRC-01, SRC-17 Phase 14A | Inspection |
| DEP-011 | The `db` service shall persist data in the named volume `pgdata`, expose port 5432 on 127.0.0.1 only, and define a healthcheck `pg_isready -U echowell -d echowell` every 5 s with 10 retries. | Must | SRC-01 | Test |
| DEP-012 | The `backend` service shall start only after `db` is healthy (`depends_on: condition: service_healthy`) and shall run `alembic upgrade head` before starting uvicorn. | Must | TRD 06 | Test |
| DEP-013 | The `backend` service shall bind-mount `backend/` and `analytics/` and run uvicorn with `--reload` so source edits take effect without rebuild. | Should | SRC-01 | Demo |
| DEP-119 | The `backend` service shall also bind-mount `database/` and `tests/fixtures/` read-only at `/app/database` and `/app/tests/fixtures`, so that `backend.cli seed test_v0_1` (roster CSVs `database/seeds/test_v0_1/`, input `tests/fixtures/pipeline_input/`; TRD 24 D-68) and `database/seeds/load_evaluation_ground_truth.py tests/fixtures/answer_key/…` find their files locally and in E2E CI (TRD 16 §4.3); the image itself stays free of `tests/` (DEP-021). Staging re-seeding runs from the CI checkout, which has these files (TRD 16 §4.4). | Must | BR-15, SRC-05 | Test (E2E job seeds successfully) |
| DEP-014 | `docker compose up` from a clean clone with `.env` copied from `.env.development.example` shall make `http://localhost:8000/api/v1/health` return HTTP 200 with `database: "ok"` within 180 s on a machine with Docker 24+. | Must | BR-17 | Test |
| DEP-015 | The local test data shall be loaded by `docker compose exec backend python -m backend.cli seed test_v0_1` (no option; TRD 06 DB-056/DB-058), which shall load the roster CSVs, ingest the `test_v0_1` dataset defined in TRD 14 and run the pipeline with profile `test_v0_1` and as-of `2026-10-30T15:00:00-05:00` (America/Chicago). | Must | BR-15, SRC-03, SRC-05 | Test |
| DEP-016 | After DEP-015, the Resident list at `http://localhost:3000/residents` shall show the filter buttons "All (10)", "Changed (2)", "Needs attention (2)", "Usual (6)" and the rows in the order R09, R10, R03, R08, R01, R02, R04, R05, R06, R07 (TRD 11 §4.13.1). | Must | BR-12, BR-15, SRC-21 | Test (E2E) |
| DEP-017 | A `demo` Compose profile shall add the service `frontend-prod`, built from `frontend/Dockerfile` (`next build` then `next start`), on port 3001, for E2E tests (TRD 16) and the demo fallback (DEP-090). | Must | RSK-12, SRC-17 | Test |
| DEP-018 | The Compose file shall not contain any secret other than local-only placeholder passwords matching `local-dev-only-*` (the Postgres superuser password `local-dev-only-postgres` and the login-role passwords `local-dev-only-migrator`, `local-dev-only-app`, `local-dev-only-readonly`, the last three also in the `.env.development.example` URLs; TRD 06 DB-057 exception, TRD 21 ENV-041); staging and production secrets shall never be referenced. | Must | BR-16, TRD 12 | Inspection |

Local setup procedure (to be reproduced verbatim in `docs/deployment.md` and `docs/reports/DEPLOYMENT_CONFIGURATION_GUIDE.md`):

1. Install Docker Desktop 4.x (or Docker Engine 24+ with Compose v2), Git, and optionally Node.js 20 LTS and Python 3.12 for running tools outside containers.
2. `git clone https://github.com/EchoWellApp/echowell.git && cd echowell`
3. `cp .env.development.example .env` (values in TRD 21 §4.6). Do not edit `JWT_SECRET` for local use unless sharing the stack on a network.
4. `docker compose up --build -d`
5. Wait until `docker compose ps` shows `db` healthy and `curl -s http://localhost:8000/api/v1/health` returns `"status":"ok"`.
6. `docker compose exec backend python -m backend.cli seed test_v0_1`, then `docker compose exec backend python database/seeds/load_evaluation_ground_truth.py tests/fixtures/answer_key/evaluation_ground_truth_v0_1.csv` (Study team alarm timing check; test_v0_1 only).
7. The seed has created `admin@example.com`, `clinician@example.com` and `researcher@example.com` with the local values of SEED_ADMIN_PASSWORD, SEED_CLINICIAN_PASSWORD and SEED_RESEARCHER_PASSWORD from `.env` (TRD 21; never printed, TRD 06 DB-057).
8. Open `http://localhost:3000`, sign in as `admin@example.com`, confirm the Resident list filters "All (10)", "Changed (2)", "Needs attention (2)", "Usual (6)".
9. Reset: `docker compose down -v` deletes the `pgdata` volume; repeat from step 4.

Database login roles (local and CI): `database/roles/provision_login_roles.sql` runs as the PostgreSQL superuser right after the
server starts (Compose: `/docker-entrypoint-initdb.d`; CI: TRD 16). It first runs `CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS btree_gist;` and sets the current database's `timezone` to `UTC` (`ALTER DATABASE … SET timezone = 'UTC'`, TRD 20 PGS-001; extensions are created only by provisioning, never by Alembic; TRD 20 §4.2,
TRD 24 D-72), then idempotently creates the group roles `echowell_migrator`,
`echowell_app`, `echowell_readonly` (NOLOGIN), makes `echowell_migrator` owner of schema `public`, and creates the login roles
`echowell_migrator_login`, `echowell_app_login`, `echowell_readonly_login` (TRD 20 §4.3) with passwords read via psql `\getenv` from
`ECHOWELL_MIGRATOR_DB_PASSWORD`, `ECHOWELL_APP_DB_PASSWORD`, `ECHOWELL_READONLY_DB_PASSWORD` (local/CI only, TRD 21). Staging,
production and AWS create the login roles through the provider console with generated secrets; the script is never run there.
The backend then connects as `echowell_app_login` (DATABASE_URL), Alembic as `echowell_migrator_login` (DATABASE_MIGRATION_URL) and
`analytics_summary.py` as `echowell_readonly_login` (DATABASE_READONLY_URL).

Compose outline (Phase 14A generates the real file from this):

```yaml
name: echowell
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: echowell
      POSTGRES_PASSWORD: local-dev-only-postgres   # local-only placeholder (TRD 06 DB-057 exception)
      POSTGRES_DB: echowell
      ECHOWELL_MIGRATOR_DB_PASSWORD: local-dev-only-migrator   # local-only values, read by \getenv in the provisioning script
      ECHOWELL_APP_DB_PASSWORD: local-dev-only-app
      ECHOWELL_READONLY_DB_PASSWORD: local-dev-only-readonly
    ports: ["127.0.0.1:5432:5432"]
    volumes:
      - "pgdata:/var/lib/postgresql/data"
      - "./database/roles/provision_login_roles.sql:/docker-entrypoint-initdb.d/10_provision_login_roles.sql:ro"  # runs once, as superuser, on an empty volume
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U echowell -d echowell"]
      interval: 5s
      retries: 10
  backend:
    build: { context: ., dockerfile: backend/Dockerfile }
    env_file: .env
    environment:
      DATABASE_URL: postgresql+psycopg://echowell_app_login:local-dev-only-app@db:5432/echowell
      DATABASE_MIGRATION_URL: postgresql+psycopg://echowell_migrator_login:local-dev-only-migrator@db:5432/echowell
      DATABASE_READONLY_URL: postgresql+psycopg://echowell_readonly_login:local-dev-only-readonly@db:5432/echowell
      PORT: "8000"
    command: sh -c "alembic upgrade head && uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload"
    ports: ["127.0.0.1:8000:8000"]
    volumes: ["./backend:/app/backend", "./analytics:/app/analytics", "./database:/app/database:ro", "./tests/fixtures:/app/tests/fixtures:ro"]  # DEP-119: seed and fixture files
    depends_on: { db: { condition: service_healthy } }
  frontend:
    image: node:20-alpine
    working_dir: /app
    env_file: .env
    environment:
      NEXT_PUBLIC_API_BASE_URL: http://localhost:8000          # origin only (TRD 21)
    command: sh -c "npm ci && npm run dev -- --hostname 0.0.0.0 --port 3000"
    ports: ["127.0.0.1:3000:3000"]
    volumes: ["./frontend:/app", "frontend_node_modules:/app/node_modules"]
    depends_on: [backend]
  frontend-prod:
    profiles: ["demo"]
    build:
      context: frontend
      args: { NEXT_PUBLIC_API_BASE_URL: "http://localhost:8000", NEXT_PUBLIC_APP_ENV: local }
    ports: ["127.0.0.1:3001:3000"]
    depends_on: [backend]
volumes:
  pgdata: {}
  frontend_node_modules: {}
```

### 4.3 Container images

| ID | Requirement | Priority | Trace | Verification |
|---|---|---|---|---|
| DEP-020 | `backend/Dockerfile` shall build from `python:3.12-slim` with the repository root as build context, copy `backend/`, `analytics/`, `database/` (seed files and role scripts) and `alembic.ini`, and install only `backend/requirements.txt` (runtime pins). | Must | SRC-01, TRD 01 | Inspection |
| DEP-021 | The backend image shall run as a non-root user (UID 10001) and shall not contain `.env` files, tests, `specs/` or `frontend/` (enforced by a root `.dockerignore`). | Must | BR-16, TRD 12 | Test (CI inspects image) |
| DEP-022 | The backend image default command shall be `sh -c "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"` (no migration step; the same uvicorn flags as the DEP-040 start command, TRD 05 API-001, API-103) so the same image runs on Render, Docker Compose and AWS App Runner; migrations run as a separate step before the new version serves traffic (DEP-040, DEP-060). | Must | SRC-01 Future AWS | Test |
| DEP-023 | `frontend/Dockerfile` shall be a multi-stage `node:20-alpine` build (`npm ci`, `npm run build`, `next start -p 3000`) that takes NEXT_PUBLIC_API_BASE_URL and NEXT_PUBLIC_APP_ENV as build arguments; it is used for local demo and E2E only, never for Netlify. | Must | SRC-17 Phase 14A, RSK-12 | Test |
| DEP-024 | `alembic.ini` shall live at the repository root with `script_location = backend/alembic`, so `alembic upgrade head` works from the repository root in every environment. | Must | contract §3, TRD 06 | Test |

### 4.4 Database provisioning (Neon)

Procedure (performed once by the DevOps owner; results recorded in `docs/deployment.md`, never secrets):

1. Sign in to Neon with the team-owned account (TRD 22, TPS ownership rules).
2. Create project `echowell`, PostgreSQL version **16**, region **AWS US East 1 (N. Virginia)** (`aws-us-east-1`), database name `echowell`.
3. The default database branch is renamed or confirmed as `main` (production). Neon branches are database branches, unrelated to Git branches.
4. As the Neon project owner role (SQL editor, once per branch-tree before any migration), run `CREATE EXTENSION IF NOT EXISTS pgcrypto; CREATE EXTENSION IF NOT EXISTS btree_gist; ALTER DATABASE echowell SET timezone = 'UTC';` (TRD 20 §4.2, PGS-001, D-72; migration 0001 only checks the extensions; on AWS RDS the master user and on Render Postgres (DEP-035) the database's admin user run the same statements). Then create roles: `echowell_migrator` (owns the schema; used through DATABASE_MIGRATION_URL only by the closed list of TRD 20 §4.3), `echowell_app` (runtime DML) and `echowell_readonly` (SELECT for researchers/exports). Grants for `echowell_app` are created by the Alembic migration defined in TRD 20 (SELECT/INSERT on `raw_sessions` and `audit_logs`; no UPDATE/DELETE).
5. Create child database branch `staging` from `main` immediately after step 4 (empty schema).
6. Copy the connection strings from the Neon console: for each branch, the **pooled** string for `echowell_app` (host contains `-pooler`) and the **direct** string for `echowell_migrator`. Also copy, per branch, the pooled string for `echowell_readonly` (DATABASE_READONLY_URL; required for staging, never set for production). Store them only in Render environment variables / environment groups (DEP-033).
7. Set compute autosuspend to the plan default (5 min) for `staging`; for `main` keep the default as well (cost, TRD 22) and accept cold starts (RSK-07).

| ID | Requirement | Priority | Trace | Verification |
|---|---|---|---|---|
| DEP-030 | The production and staging databases shall run PostgreSQL major version 16. | Must | contract §3 | Inspection (`SELECT version()`) |
| DEP-031 | The Neon project shall be created in region `aws-us-east-1`; no EchoWell data shall be stored outside the United States. | Must | BR-16, TRD 22 | Inspection |
| DEP-032 | The runtime backend shall connect with role `echowell_app` through the Neon pooled endpoint; Alembic shall connect with role `echowell_migrator` through the direct (non-pooled) endpoint supplied in DATABASE_MIGRATION_URL (TRD 21). | Must | BR-16, TRD 12, TRD 21 | Test |
| DEP-033 | Database connection strings shall be stored only in Render environment variables (service variables or the environment's environment group, never in `render.yaml`) and, for staging re-seeding only, in the GitHub Actions secret `STAGING_DATABASE_URL`; the production connection string shall never be stored in GitHub. | Must | BR-16, TRD 12, TRD 16 | Inspection |
| DEP-034 | All connections to Neon shall use TLS (`sslmode=require` in the connection string). | Must | BR-16, TRD 12 | Test |
| DEP-035 | Render Postgres 16 (paid instance type in `ohio` (the region of `echowell-api`); the free instance type expires and is not used) may replace Neon for either environment only if Neon is unavailable to the team; the switch shall require only the D-72 provisioning step run as the database's admin user first (verify before switching that this user may create the extensions and roles) (extensions, `timezone` = `UTC`, group and login roles, `echowell_migrator` as schema owner; TRD 20 §4.2–§4.3), then a change of DATABASE_URL, DATABASE_MIGRATION_URL and DATABASE_READONLY_URL, followed by `pg_dump`/`pg_restore` of the data (restored as `echowell_migrator`, `--no-owner`). | May | SRC-01, D-72 | Analysis |

### 4.5 Backend service (Render)

Render replaces Railway as the interim backend host (TRD 24 D-153). Team members already deploy `backend/Dockerfile` (python:3.12-slim) from `main` to a Render web service; the procedure below is the target configuration that FEAT-081 records as the Blueprint `render.yaml` and FEAT-088 applies.

Procedure:

1. In Render (team-owned workspace, TRD 22) create project `echowell` with two environments: `production` and `staging`. Each environment holds one web service, one cron job and one environment group. The existing web service `echowell-api` (already deployed from `main`, URL `https://echowell-api-rraf.onrender.com`) is the staging web service and is kept, not recreated; it is moved from the Free to the Starter instance type (DEP-042). The production web service `echowell-backend-production` is created later, when production is needed, in the same region (TRD 24 D-154, D-156). Render is a temporary staging and prototyping platform until the AWS move (D-OWNER-3, D-157).
2. Create the web services from the Blueprint `/render.yaml` (Dashboard → New → Blueprint, repository `EchoWellApp/echowell`, branch `main`) or, equivalently, by hand (New → Web Service). Settings per service:
   - Name: `echowell-api` (environment `staging`) and `echowell-backend-production` (environment `production`).
   - Runtime: Docker; Dockerfile path `./backend/Dockerfile`; Docker build context `.` (repository root).
   - Branch: `main`. Auto-deploy: "On commit" in `staging` (`autoDeployTrigger: commit`: every merge to `main` deploys; it has passed its pull request's CI first, and `deploy-staging.yml` verifies the deployed commit and runs the smoke tests, TRD 16; changed on 20 Dec 2026 by the project coordinator from "After CI checks pass": Render then waits for every GitHub check on the commit, including the `wait-for-staging` job of `deploy-staging.yml`, which waits for this deploy, so neither finished and Render skipped the commit). In `production` auto-deploy is off (`autoDeployTrigger: off`); the service is deployed only by `deploy-production.yml` through the Render API with the released commit (§4.10, D-99).
   - Pre-deploy command: `alembic upgrade head` (runs in a separate instance from the new image, with the service's environment variables, after the build and before the new version starts; a failure aborts the deploy and the previous version keeps serving, DEP-065).
   - Docker command: none. The image `CMD` runs uvicorn on `$PORT` with `--proxy-headers --forwarded-allow-ips='*'` (DEP-022; client IP from `X-Forwarded-For`, TRD 05 API-103), and the backend takes `GIT_SHA` from Render's `RENDER_GIT_COMMIT` when `GIT_SHA` is unset. Render does not run a quoted `sh -c '...'` command as written (§8).
   - Health check path `/api/v1/health` (DEP-041).
   - Build filters (included paths): `backend/**`, `analytics/**`, `database/**`, `alembic.ini` (other changes do not redeploy the backend; `database/` is in the image since the seed files were added to it).
   - Instance type: Starter (always on). The Free instance type shall not be used: it spins down after 15 minutes without traffic and offers no pre-deploy command, Shell or SSH (RSK-07).
   - Instances: 1 (no autoscaling). Region: `ohio` (US East), the region of the existing `echowell-api` service (TRD 24 D-156); the region cannot be changed after creation, so the production service is created in the same region.
   - Restart: Render restarts a crashed instance automatically; there is no restart-policy setting.
3. Default domains: `echowell-api-rraf.onrender.com` (staging, existing) and `echowell-backend-production.onrender.com` (production, once created) (Render derives the `onrender.com` subdomain from the service name; if Render appends a suffix because the name is taken, the assigned name is recorded in `docs/deployment.md` and in GitHub Actions variables `STAGING_API_BASE_URL` / `PRODUCTION_API_BASE_URL`, and the CSP of TRD 12 §4.9 is updated). TLS certificates are issued and renewed automatically. A custom domain (Settings → Custom Domains, with a CNAME to the `onrender.com` name) is out of scope until OQ-07 decides one. The web service created by the team before D-153 is `echowell-api` (`https://echowell-api-rraf.onrender.com`, see README); FEAT-088 either recreates it under the names above or records `echowell-api` as the staging service name and origin in `docs/deployment.md`, the GitHub variables and the CSP (decision pending with the DevOps owner). An `onrender.com` subdomain is fixed when the service is created; renaming the service does not change it.
4. Set environment variables per the TRD 21 §4.7 matrix: the variables shared by the web service and the cron job go into the environment group `echowell-staging-shared` / `echowell-production-shared` (DATABASE_URL, APP_ENV, PIPELINE_PROFILE, PIPELINE_AS_OF (staging only), FACILITY_NAME, FACILITY_TZ, NIGHTLY_RUN_HOUR_LOCAL, LOG_LEVEL, LOG_FORMAT, SENTRY_DSN); the web-only variables (DATABASE_MIGRATION_URL, DATABASE_READONLY_URL (staging only), JWT_SECRET, JWT_EXPIRES_MINUTES, CORS_ORIGINS, CORS_ORIGIN_REGEX (staging only), RATE_LIMIT_LOGIN, RATE_LIMIT_INGEST, DATA_SOURCE_LABEL) are set on the web service only. Secrets are declared `sync: false` in `render.yaml` and entered only in the dashboard. Secret files are not used (every setting is an environment variable, TRD 21). `GIT_SHA` is not set as a variable: the Docker command exports it from `RENDER_GIT_COMMIT`, which Render sets to the deployed commit in both environments (for production the commit passed by `deploy-production.yml`). `PORT` is injected by Render (default 10000) and not set by hand.
5. Deploy; verify `GET https://<backend-domain>/api/v1/health` returns 200 and `version` equals the deployed commit SHA.
6. Add a cron job per environment (New → Cron Job, or from the Blueprint): `echowell-nightly-staging` and `echowell-nightly-production`, same repository, branch `main`, runtime Docker, Dockerfile `./backend/Dockerfile`, build context `.`, `ohio` (the region of `echowell-api`), deployed like the web service (staging: auto-deploy "On commit"; production: auto-deploy off, deployed by `deploy-production.yml`), schedule `0 7,8 * * *` (Render cron schedules are always UTC), command `python -m backend.jobs.nightly_run`, no pre-deploy command, no public URL, no health check. Its only variables are those of the environment group (step 4; DATABASE_URL is the app role) — never DATABASE_MIGRATION_URL, DATABASE_READONLY_URL, JWT_SECRET or CORS settings (TRD 12 SEC-111, TRD 21 ENV-053). Render runs at most one run of a cron job at a time and does not retry a failed run. The job proceeds only when facility-local time is 02:xx and that night has not yet run (DST-safe), otherwise it exits 0 after the missing-run check of TRD 17 LOG-111.
7. Workspace settings: Notifications → e-mail (and optionally Slack) for failed deploys and service failures to the DevOps owner (TRD 17 §4.8); record the outbound IP ranges shown under the service's Connect → Outbound in `docs/deployment.md` (needed only if a provider later restricts inbound IPs; Neon Free does not, so the database is protected by password and TLS).

`render.yaml` outline (Blueprint; staging shown, production identical except the `-production` names, `APP_ENV`/`PIPELINE_PROFILE` values, no `PIPELINE_AS_OF`/`DATABASE_READONLY_URL`/`CORS_ORIGIN_REGEX`, and `autoDeployTrigger: off`):

```yaml
envVarGroups:
  - name: echowell-staging-shared        # web service + cron job (DEP-046 variable list)
    envVars:
      - { key: APP_ENV, value: staging }
      - { key: PIPELINE_PROFILE, value: test_v0_1 }
      - { key: PIPELINE_AS_OF, value: "2026-10-30T15:00:00-05:00" }
      - { key: FACILITY_NAME, value: Demo Facility }
      - { key: FACILITY_TZ, value: America/Chicago }
      - { key: NIGHTLY_RUN_HOUR_LOCAL, value: "2" }
      - { key: LOG_LEVEL, value: INFO }
      - { key: LOG_FORMAT, value: json }
      - { key: DATABASE_URL, sync: false }  # secret, set in the dashboard
      - { key: SENTRY_DSN, sync: false }    # optional secret
services:
  - type: web
    name: echowell-api
    runtime: docker
    repo: https://github.com/EchoWellApp/echowell
    branch: main
    autoDeployTrigger: commit               # production: off (deployed by deploy-production.yml)
    region: ohio  # region of echowell-api (D-156); a region cannot be changed
    plan: starter
    numInstances: 1
    dockerfilePath: ./backend/Dockerfile
    dockerContext: .
    # no dockerCommand: the image CMD runs uvicorn on $PORT with the proxy flags (DEP-022)
    preDeployCommand: alembic upgrade head  # DEP-040: migrations never run in the web start command
    healthCheckPath: /api/v1/health
    buildFilter:
      paths: ["backend/**", "analytics/**", "database/**", "alembic.ini"]
    envVars:
      - fromGroup: echowell-staging-shared
      - { key: DATABASE_MIGRATION_URL, sync: false }
      - { key: DATABASE_READONLY_URL, sync: false }   # staging only
      - { key: JWT_SECRET, sync: false }
      - { key: CORS_ORIGINS, value: https://echowell-cwfg.netlify.app }
      - { key: CORS_ORIGIN_REGEX, value: '^https://deploy-preview-\d+--echowell-cwfg\.netlify\.app$' }
      # JWT_EXPIRES_MINUTES, RATE_LIMIT_LOGIN, RATE_LIMIT_INGEST, DATA_SOURCE_LABEL as TRD 21 §4.7
  - type: cron
    name: echowell-nightly-staging
    runtime: docker
    repo: https://github.com/EchoWellApp/echowell
    branch: main
    autoDeployTrigger: commit               # production: off
    region: ohio  # region of echowell-api (D-156); a region cannot be changed
    plan: starter
    schedule: "0 7,8 * * *"                 # UTC
    dockerfilePath: ./backend/Dockerfile
    dockerContext: .
    dockerCommand: python -m backend.jobs.nightly_run
    buildFilter:
      paths: ["backend/**", "analytics/**", "database/**", "alembic.ini"]
    envVars:
      - fromGroup: echowell-staging-shared
```

| DEP-040 | The Render web service shall run migrations only as its pre-deploy command `alembic upgrade head`, and its start (Docker) command shall run `uvicorn backend.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips="*"` (no migration step; it only exports `GIT_SHA` from `RENDER_GIT_COMMIT` first, §4.5 step 2; the proxy flags make the left-most `X-Forwarded-For` address the client IP, TRD 05 API-001, API-103). Because Render runs the pre-deploy command with the service's environment variables, DATABASE_MIGRATION_URL is a variable of the web service only (never of the environment group or the nightly cron job); application code (request handling, pipeline, jobs) shall never read it: only `backend/alembic/env.py` and the closed list of TRD 20 §4.3 (`seed`, `reset-test-db`, `purge-resident`, `rebuild`, `set-config` and `database/seeds/load_evaluation_ground_truth.py`) may, enforced by an import-boundary test (TRD 06, TRD 24 D-58, RSK-15). | Must | contract task, TRD 06, TRD 12 SEC-111 | Inspection; Test |
| DEP-041 | The Render health check path shall be `/api/v1/health`; a deploy whose new instance does not return 200 on it shall not receive traffic: Render keeps the previous deploy serving and marks the new deploy failed when it does not become healthy within Render's deploy window (about 15 minutes; the platform timeout is not configurable). | Must | TRD 17 | Demo |
| DEP-042 | The backend web service shall run exactly 1 instance in staging and production on a paid always-on instance type (Starter); the Free instance type (spin-down after 15 minutes idle, no pre-deploy command) shall not be used for either environment. | Must | RSK-07 | Inspection |
| DEP-046 | The nightly full pipeline run shall be executed by a separate Render cron job (`echowell-nightly-staging`, `echowell-nightly-production`) running `python -m backend.jobs.nightly_run` on schedule `0 7,8 * * *` UTC; there shall be no in-process scheduler in the backend. | Must | contract R18, contract §7 trigger | Inspection |
| DEP-047 | `backend.jobs.nightly_run` shall start a run (trigger `nightly`, scope all) only when the current facility-local hour (FACILITY_TZ) equals `NIGHTLY_RUN_HOUR_LOCAL` (default 2, i.e. between 02:00 and 02:59) and no `pipeline_runs` row with trigger `nightly` and status `running` or `succeeded` exists for that facility-local date; otherwise it shall exit 0 without running. | Must | contract R18 | Test |
| DEP-048 | The nightly cron job shall never run `alembic upgrade` (it has no pre-deploy command); it shall exit non-zero if the database schema revision differs from the revision bundled in its image. | Must | DEP-060 | Test |
| DEP-043 | Render auto-deploy "On commit" (`autoDeployTrigger: commit`) shall be set on the `staging` web service and cron job, so that every merge to `main` (which has passed its pull request's GitHub checks, TRD 16) is deployed to staging and then verified by `deploy-staging.yml` (changed on 20 Dec 2026 by the project coordinator from "After CI checks pass": Render then waits for every GitHub check on the commit, including the `wait-for-staging` job of `deploy-staging.yml`, which waits for this deploy, so neither finished and Render skipped the commit); a production release deploys only a commit whose required checks passed and whose staging deploy run succeeded (TRD 16 CIC-053). | Must | BR-17, TRD 16 | Demo |
| DEP-044 | The Render configuration of all four services (two web services, two cron jobs) and the two environment groups shall be stored as code in the Blueprint `/render.yaml` (secret values never: `sync: false`); dashboard-only settings (project and environments, secret values, notifications, custom domain, Blueprint sync) shall be listed in `docs/deployment.md`. | Must | SRC-17 Phase 14A | Inspection |
| DEP-045 | The backend shall serve only HTTPS through the Render edge (automatic TLS certificates); HTTP requests shall be redirected by the platform, and the backend shall send `Strict-Transport-Security: max-age=31536000; includeSubDomains` in staging and production (TRD 12 SEC-062). | Must | BR-16, TRD 12 | Test |

### 4.6 Frontend site (Netlify)

Procedure:

Two Netlify sites are built from the same repository, one per environment (D-99):

1. In Netlify (team-owned team, TRD 22) "Add new site → Import from Git" → `EchoWellApp/echowell` twice: the staging site `echowell-cwfg` and the production site `echowell-prod` (if a name is taken, record the actual name in `docs/deployment.md` and in the GitHub variables of TRD 16 §4.9).
2. Build settings of both sites (also in `/netlify.toml`): base directory `frontend/`, build command `node scripts/check-csp.mjs && npm run build` (TRD 12 SEC-070), publish directory `.next`, Node version 20, plugin `@netlify/plugin-nextjs`.
3. Staging site: production branch `main` with auto publishing on (every merge to `main` deploys staging); branch deploys off; deploy previews on for pull requests.
4. Production site: builds stopped ("Stop builds"), branch deploys and deploy previews off, so no Git event builds or publishes it; it is published only by `deploy-production.yml` with the Netlify CLI (`netlify deploy --build --prod`) from the checked-out release commit (§4.10). Record its site ID in the GitHub variable `NETLIFY_PRODUCTION_SITE_ID`.
5. Site environment variables (TRD 21 §4.7), set per site for all deploy contexts: staging site `NEXT_PUBLIC_API_BASE_URL` = staging backend origin and `NEXT_PUBLIC_APP_ENV` = `staging` (deploy previews use the same values); production site `NEXT_PUBLIC_API_BASE_URL` = production backend origin and `NEXT_PUBLIC_APP_ENV` = `production`.
6. Merge a commit to `main`, open the staging site, confirm the login page renders and the browser network tab shows calls only to the staging backend; the production site is checked after the first release (§4.10).

`netlify.toml` outline (repository root):

```toml
[build]
  base    = "frontend"
  command = "node scripts/check-csp.mjs && npm run build"
  publish = ".next"
  ignore  = "git diff --quiet $CACHED_COMMIT_REF $COMMIT_REF -- . ../netlify.toml"

[build.environment]
  NODE_VERSION = "20"
  NEXT_TELEMETRY_DISABLED = "1"

[[plugins]]
  package = "@netlify/plugin-nextjs"

# NEXT_PUBLIC_API_BASE_URL and NEXT_PUBLIC_APP_ENV are site environment variables (one value per site, §4.6 step 5),
# not deploy-context blocks: both sites build `main`, so a context cannot tell staging from production (D-99).

# Copied verbatim from TRD 12 §4.9 (the only owner of this header set; do not edit here).
[[headers]]
  for = "/*"
  [headers.values]
    Strict-Transport-Security = "max-age=31536000; includeSubDomains"
    X-Content-Type-Options = "nosniff"
    X-Frame-Options = "DENY"
    Referrer-Policy = "no-referrer"
    Permissions-Policy = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
    Content-Security-Policy = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self' https://echowell-api-rraf.onrender.com https://echowell-backend-production.onrender.com; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; upgrade-insecure-requests"
```

| ID | Requirement | Priority | Trace | Verification |
|---|---|---|---|---|
| DEP-050 | Both Netlify sites shall use base directory `frontend/`, build command `node scripts/check-csp.mjs && npm run build` (TRD 12 SEC-070), Node 20 and the `@netlify/plugin-nextjs` plugin. | Must | SRC-01, contract task | Inspection |
| DEP-051 | NEXT_PUBLIC_API_BASE_URL shall be set per Netlify site so that the production site calls only the production backend and the staging site, including its deploy previews, calls only the staging backend. | Must | BR-16, TRD 21, D-99 | Test |
| DEP-052 | The Netlify staging site shall skip a build when no file under `frontend/` and no `netlify.toml` changed between commits (ignore command), to conserve build minutes; the production site builds only in release runs. | Should | RSK-07, TRD 22 | Demo |
| DEP-053 | The frontend shall send the security headers of TRD 12 §4.9 (copied verbatim into the `netlify.toml` outline) on every response. | Must | BR-16, TRD 12 | Test |
| DEP-054 | Netlify deploy previews shall never be configured with the production backend URL. | Must | BR-16 | Inspection |

### 4.7 Migrations on deploy

| ID | Requirement | Priority | Trace | Verification |
|---|---|---|---|---|
| DEP-060 | Database schema changes shall be applied only by Alembic (`alembic upgrade head`) as the Render pre-deploy command (DEP-040; on AWS a one-off migration task, DEP-117); no manual DDL shall be run against staging or production. The single exception is the D-71 staging test-database reset (`reset-test-db`: `alembic downgrade base` then `alembic upgrade head`), run only from the re-seed step of the `deploy-staging.yml` workflow that runs after merges to `main` (TRD 16 §4.4), only against the staging database and only with PIPELINE_PROFILE=`test_v0_1`, never in production (TRD 06 DB-029, TRD 24 D-71). | Must | TRD 06, TRD 20, D-71 | Inspection |
| DEP-061 | Every migration merged to `main` shall be backward compatible with the previous release (expand/contract: add columns/tables first, remove in a later release), so that the previous backend deployment keeps working if the new deployment fails its healthcheck. | Must | DEP-041 | Inspection (PR review) |
| DEP-062 | Every migration shall be applied to the Neon `staging` database branch by the staging deploy that follows its merge to `main`, and pass the staging smoke tests, before a release containing it is deployed to production; `deploy-production.yml` refuses a commit whose `deploy-staging.yml` run did not succeed (TRD 16 CIC-053). | Must | BR-17, D-99 | Inspection |
| DEP-063 | Before a release that contains a migration is deployed to production, the DevOps owner shall create a Neon branch `pre-<short-sha>` from `main` as a restore point and delete it after 7 days if unused. | Must | BR-02 | Inspection |
| DEP-064 | Alembic shall use a PostgreSQL advisory lock (key `0x45434857`, "ECHW") during upgrade so two concurrent starts cannot apply migrations twice. The lock shall be transaction-scoped (`pg_advisory_xact_lock(0x45434857)` taken at the start of the migration transaction in `backend/alembic/env.py`, released at commit or rollback), never session-level, as TRD 06 DB-021 requires for all advisory locks (TRD 24 D-120). | Should | TRD 06, D-120 | Test |
| DEP-065 | If `alembic upgrade head` fails, the process shall exit non-zero so the Render deploy fails (status "pre-deploy failed") and the previous deploy stays live. | Must | DEP-041 | Test |

### 4.8 Seeding and bootstrap rules

The backend provides a CLI module `backend/cli.py` (invoked as `python -m backend.cli <command>`):

| Command | Effect | Allowed APP_ENV |
|---|---|---|
| `bootstrap` | Idempotent: creates the facility row from FACILITY_NAME and FACILITY_TZ if missing; verifies that `config_parameters` holds the rows of both profiles `production` and `test_v0_1` seeded by migration `0002_seed_config_parameters` (TRD 20 PGS-024) and exits with code 2 naming any missing row; it never inserts or overwrites `config_parameters` rows (TRD 24 D-85). | all |
| `create-user --email E --display-name N --role R` | Creates a user (`users.display_name` is NOT NULL, TRD 20; syntax as TRD 05 §8); password read from an interactive prompt (`getpass`) or from stdin with `--password-stdin`; refuses an invalid or already used e-mail, an unknown role or a password that violates the policy with exit code 2 and no change (TRD 24 D-86). | all |
| `create-api-key --name N [--device D] [--scope S]…` | Creates an API key with one or more scopes (`--scope` optional and repeatable, default `ingest:write`; syntax defined by TRD 12 SEC-020, scopes by SEC-022); prints the key once; refuses an unknown scope or device with exit code 2 and no change (TRD 24 D-86). | all |
| `revoke-api-key --name N` | Sets `api_keys.active = false` (audited; TRD 12 SEC-024); refuses an unknown name with exit code 2 and no change (TRD 24 D-86). | all |
| `import-master-data --dir D` | Idempotent upsert of the facility, residents, devices and device assignments from CSV files `facilities.csv`, `residents.csv`, `devices.csv`, `device_assignments.csv` in directory D (format TRD 06 DB-060; the test roster is `database/seeds/test_v0_1/`, TRD 20 §4.12); master data has no API endpoints in the MVP (contract R4). | all |
| `withdraw-resident <resident_code> --on <YYYY-MM-DD>` | Sets resident status `withdrawn` and `withdrawn_on` (audited `resident.withdrawn`; TRD 06 DB-062, TRD 23 DME-009). | all |
| `seed test_v0_1 [--master-only] [--reset]` | Runs the `import-master-data` step on `database/seeds/test_v0_1/` (facility "Demo Facility"), upserts the test users and the API key `test-ingest` from SEED_ADMIN_PASSWORD, SEED_CLINICIAN_PASSWORD, SEED_RESEARCHER_PASSWORD and SEED_INGEST_API_KEY without printing them (TRD 06 DB-056/DB-057, idempotent), then ingests SRC-05 (`tests/fixtures/pipeline_input/`) through the ingest service with `ingest_batches.source = seed` and runs the pipeline with profile `test_v0_1` and as-of `2026-10-30T15:00:00-05:00`, giving a fully populated test system (TRD 06 DB-058; TRD 24 D-68); `--master-only` stops after the roster, users and API key; refused in production (DEP-070); `--reset`: see `reset-test-db` (TRD 24 D-71). It does not load `evaluation_ground_truth`; run `python database/seeds/load_evaluation_ground_truth.py tests/fixtures/answer_key/evaluation_ground_truth_v0_1.csv` afterwards (refuses when APP_ENV=production or PIPELINE_PROFILE is not `test_v0_1`; `backend/cli.py` never references that table). | local, staging, test |
| `set-config --profile P --key K --value '<json>' --reason "<text>"` | Admin/operator only; runs as `echowell_migrator` (DATABASE_MIGRATION_URL). Validates the JSON value against the key's schema (TRD 07 ANL-029, TRD 10 ING-017); refuses unknown keys and invalid values with exit code 2 and no change; otherwise updates the `config_parameters` row and writes one `audit_logs` row `config.changed` (`details`: profile, key, old, new, reason) in the same transaction. For an algorithm key (TRD 07 §4.7) it prints "Algorithm key changed: run python -m backend.cli rebuild --profile P --confirm REBUILD"; until that rebuild runs, ingest and nightly runs end `failed` with `config_changed_requires_rebuild` (ANL-032). Operational keys take effect at the next run or request (TRD 24 D-56, D-69). | all |
| `run-pipeline --scope all [--profile P]` | Runs the full pipeline and records a `pipeline_runs` row with trigger `manual`. | all |
| `rebuild --profile P --confirm REBUILD` | After an algorithm-key change only: connects with DATABASE_MIGRATION_URL (`echowell_migrator`), runs the full pipeline (trigger `manual`) with `rebuild=True`, which deletes and recomputes each resident's `baselines` inside that resident's transaction; audited `pipeline.rebuild` (TRD 07 ANL-032, TRD 24 D-56). Run by the operator from the Render Shell (or SSH) of the environment's web service, or as a Render one-off job of that service, never by the web service process. | all |
| `export-openapi` | Prints the OpenAPI JSON to stdout and writes no file; CI redirects the output and diffs it with the committed `docs/api_reference/openapi.json` (TRD 16 CIC-018), and a developer regenerates the committed file with `python -m backend.cli export-openapi > docs/api_reference/openapi.json` (TRD 24 D-89). | all |
| `reset-test-db` | As `echowell_migrator`: `alembic downgrade base` then `alembic upgrade head` (empty schema with triggers, grants and `config_parameters` seed; no TRUNCATE, no purge path); refused unless APP_ENV ∈ {local, test, staging} and PIPELINE_PROFILE = `test_v0_1`; on staging it runs only from the deploy-staging re-seed step (DEP-060 exception, TRD 06 DB-024, DB-029, TRD 24 D-71); the downgrade never drops the extensions (D-72) and the reset writes its `seed.reset` audit row after the upgrade. `seed test_v0_1 --reset` = `reset-test-db` + `seed test_v0_1`. | local, test, staging (re-seed step only) |
| `purge-resident <code> --confirm <code>` | IRB-directed deletion of a withdrawn resident's data (TRD 06 DB-064, OQ-11). | all |
| `resolve-data-alert --id <uuid> --reason "<text>"` | Admin/operator only; runs with DATABASE_URL (role `echowell_app`, which may update `data_alerts`, TRD 20 PGS-021). Sets the open `review_flagged_data_problem` data alert `<uuid>` to `resolved` with `resolved_at` = now and writes one `audit_logs` row `data_alert.resolved` (`details`: alert_id, kind, reason, operator) in the same transaction; refuses with exit code 2 and no change for an unknown id, a data alert of any other kind or one that is not open (TRD 02 FR-297, TRD 23, TRD 13 TST-189). | all |

| ID | Requirement | Priority | Trace | Verification |
|---|---|---|---|---|
| DEP-070 | `python -m backend.cli seed` shall exit with code 2 and message "seeding is not allowed in production" without touching the database when APP_ENV is `production`. | Must | BR-16, DEP-007 | Test |
| DEP-071 | `seed --reset` shall run `reset-test-db` (TRD 06 DB-024: downgrade base, upgrade head) and then the seed; it shall refuse to run unless APP_ENV is `local`, `staging` or `test` and PIPELINE_PROFILE is `test_v0_1`, and shall write an `audit_logs` row (actor_type system, action `seed.reset`, TRD 12 §4.12) into the freshly created table (TRD 24 D-71). | Must | BR-16 | Test |
| DEP-072 | `bootstrap` shall be idempotent: running it twice shall leave the database identical to running it once. | Must | TRD 06 | Test |
| DEP-073 | Production shall contain only the facility row, `config_parameters`, users, API keys and data received from devices or CSV upload of study data; no row with `ingest_batches.source = seed` shall exist in production. | Must | DEP-007 | Test (SQL check in smoke test) |
| DEP-074 | Staging shall be re-seeded with `seed test_v0_1 --reset` after every deploy that contains a migration or a change under `analytics/`, so that staging always reflects the answer key. | Should | BR-15 | Demo |
| DEP-075 | The first production admin user shall be created with `python -m backend.cli create-user --email <admin email> --display-name <name> --role admin` run by a team member in the Render Shell (dashboard → `echowell-backend-production` → Shell, or SSH to that service), which runs inside the production container with its environment variables; the password shall be entered interactively and never written to a file, shell history or chat. | Must | BR-16, TRD 12 | Inspection |

### 4.9 Step-by-step: staging deploy (automatic on every merge to `main`)

1. Open a PR from a short-lived `feat/...`, `fix/...`, `docs/...` or `chore/...` branch directly to `main` (TRD 18 GIT-012); CI (TRD 16) must be green and the PR approved; Netlify posts a deploy preview of the staging site pointing to the staging backend.
2. Merge the PR into `main`.
3. Render `staging` deploys the merge commit ("On commit", DEP-043), builds `backend/Dockerfile` for the web service and the cron job, runs the pre-deploy command `alembic upgrade head`, starts uvicorn and switches traffic once the health check passes.
4. Netlify builds and publishes the staging site `echowell-cwfg` from `main`.
5. GitHub Actions `deploy-staging.yml` (TRD 16 §4.4, triggered by the push to `main`) waits until `GET /api/v1/health` reports `version` = merged SHA, re-seeds the staging database if DEP-074 applies, and runs the staging smoke tests (DEP-080).
6. The algorithm lead reviews the staging dashboard (Resident list filters 10 / 2 / 2 / 6, R09 chart with the alarm) before that commit is chosen for a production release.

Production is not touched by any of these steps.

### 4.10 Step-by-step: production release (manual, deliberate)

1. Choose a `main` commit whose required checks passed and whose `deploy-staging.yml` run succeeded (step 4.9.5), and the version `vX.Y.Z` (TRD 18 §4.7).
2. If the release contains a migration, create Neon restore database branch `pre-<short-sha>` from `main` (DEP-063) and take the DEP-096 dump.
3. Run the GitHub Actions workflow `deploy-production.yml` manually (`workflow_dispatch`, inputs `sha` and `version`; TRD 16 §4.5). The workflow first verifies, before any approval is asked for, that the commit is on `main`, its required checks passed and its staging deploy succeeded (job `verify`, "Wait for CI" semantics, TRD 16 CIC-053; TRD 24 D-165); if any check fails the run stops and no reviewer is asked. Only the following `deploy` job uses the GitHub environment `production`, so it then waits until a required reviewer approves.
4. After approval the workflow triggers a Render deploy of that commit for the production web service and cron job through the Render API (`commitId` = SHA; pre-deploy `alembic upgrade head`, health check; `GIT_SHA` comes from `RENDER_GIT_COMMIT`) and waits until both deploys are `live`; publishes the Netlify production site with `netlify deploy --build --prod` from the same commit; waits for `version` = released SHA; runs the production smoke tests (DEP-081); then creates the Git tag `vX.Y.Z` and a GitHub Release.
5. If smoke tests fail, follow the rollback procedure (4.12) within 30 minutes; no tag is created.

### 4.11 Post-deploy smoke tests

Smoke tests live in `tests/smoke/` (pytest marker `smoke`) and read their targets from SMOKE_API_BASE_URL, SMOKE_FRONTEND_URL, SMOKE_EXPECTED_SHA and, for staging only, SMOKE_USER_EMAIL / SMOKE_USER_PASSWORD (TRD 21 §4.5).

| ID | Requirement | Priority | Trace | Verification |
|---|---|---|---|---|
| DEP-080 | Staging smoke tests shall verify: (a) health 200 with `database: "ok"` and `version` = expected SHA; (b) frontend `/login` returns 200; (c) login with the staging smoke user (the seeded `researcher@example.com`, password from the GitHub secret `STAGING_SEED_RESEARCHER_PASSWORD`, TRD 16 §4.4; D-71) succeeds; (d) `GET /api/v1/residents` summary equals changed 2 / needs_attention 2 / learning 0 / usual 6 (TRD 24 D-114); (e) `GET /api/v1/residents/R09` reports `alarm_on` with alarm since Oct 21; (f) `GET /api/v1/alerts` lists open alarms R09 and R10 and `GET /api/v1/data-alerts` lists exactly R08 baseline stuck, R05 possible other speaker, R03 many set aside, D02 silent Oct 12; (g) `GET /api/v1/analytics` reports 281 of 300 received and 267 of 300 used; (h) a CORS preflight from the staging frontend origin is allowed and one from `https://example.org` is refused; (i) `Strict-Transport-Security` is present on API responses and an `http://` request is redirected to `https://` (TRD 13 TST-135); (j) the TLS check of TRD 12 SEC-066 (TLS 1.1 refused, TLS 1.2 accepted) passes on both origins. | Must | BR-12, BR-15, TRD 12 | Test |
| DEP-081 | Production smoke tests shall be unauthenticated and read-only: (a) health 200, `database: "ok"`, `version` = expected SHA; (b) frontend `/login` returns 200 over HTTPS; (c) `GET /api/v1/residents` without token returns 401 with an RFC 7807 body; (d) `POST /api/v1/sessions` without API key returns 401; (e) HSTS header present on both origins and an `http://` request redirected to `https://` (TRD 13 TST-135); (f) `GET /api/v1/audio` returns 404; (g) the TLS check of TRD 12 SEC-066 (TLS 1.1 refused, TLS 1.2 accepted) passes on both origins. | Must | BR-16, TRD 12, TRD 17 | Test |
| DEP-082 | A smoke test run shall finish within 5 minutes, including the wait for the new version (polling every 15 s, timeout 15 min counted separately). | Should | TRD 16 | Test |
| DEP-083 | After a production deploy, a team member shall complete a manual authenticated check (log in, open Residents, open one resident, sign out) and record the result in the GitHub Release notes. | Should | BR-12 | Demo |

### 4.12 Rollback

| Failure | Action | Time target |
|---|---|---|
| Frontend broken, backend fine | Netlify → Deploys → select last good deploy → "Publish deploy". Then revert the commit on `main` by PR. | 5 min |
| Backend fails health check or pre-deploy | Nothing to do immediately; Render keeps the previous deploy serving and reports the failed deploy (notification e-mail). Fix forward by PR. | 0 min |
| Backend healthy but functionally broken, no migration | Render dashboard → web service → Events → last good deploy → "Rollback" (re-runs that deploy's image without a rebuild; current environment variables apply), and the same for the cron job. Render then turns auto-deploy off on the rolled-back service: re-enable it in `staging` after the revert is merged. Revert the commit on `main` by PR; for production, run `deploy-production.yml` for the fixed commit. | 10 min |
| Backend broken after an additive migration | Roll back as above (schema is backward compatible, DEP-061). A rollback does not re-run the pre-deploy command or any other operational command (migrations, seeding, bootstrap); run them by hand if needed (confirmed by the algorithm lead, TRD 24 D-158). If the older image cannot work with the newer database revision, revert on `main` by PR and deploy forward instead. Do not run `alembic downgrade` in production. | 10 min |
| Data damaged by a migration or bug | Stop ingestion (deactivate API keys with `python -m backend.cli revoke-api-key --name N`, §4.8), restore Neon `main` from `pre-<short-sha>` branch or PITR timestamp (4.13), redeploy the matching backend, re-run `run-pipeline --scope all`, then issue new device keys with `python -m backend.cli create-api-key` (revoked keys stay revoked; there is no re-activate command) and give them to Team 1. Record incident in GitHub issue labelled `incident`. | 60 min |

| ID | Requirement | Priority | Trace | Verification |
|---|---|---|---|---|
| DEP-085 | Every production deploy shall be reversible to the previous frontend and backend version within 10 minutes without a code change, using the platform "Publish deploy" (Netlify) and "Rollback" (Render) actions. | Must | NFR (TRD 03) | Demo (rehearsed once before 15 Nov 2026) |
| DEP-086 | `alembic downgrade` shall not be executed against production; schema rollback in production shall be done only by restoring a Neon branch or PITR point. | Must | BR-02 | Inspection |
| DEP-087 | After any restore, the full pipeline shall be re-run (`run-pipeline --scope all`) because all derived tables are rebuildable from `raw_sessions` (SRC-02), and the rebuild shall reproduce previously frozen baselines (ASM-07). | Must | BR-02, BR-09, SRC-02 | Test |

### 4.13 Backups and restore

| ID | Requirement | Priority | Trace | Verification |
|---|---|---|---|---|
| DEP-095 | Interim production data shall be protected by Neon point-in-time restore for the history window of the Neon plan in use (TRD 22) plus the weekly dump of DEP-096, under the interim waiver of TRD 03 NFR-024 (TRD 24 D-60); the window in force shall be recorded in `docs/deployment.md`. | Must | BR-02, TRD 22 | Inspection |
| DEP-096 | A logical backup `pg_dump --format=custom --no-owner` of the production database shall be taken weekly (Mondays) and before every release containing a migration, by the data steward from a UND-managed workstation, encrypted at rest, and stored only on storage approved for the study's research data (OQ-01; interim: the UND-managed storage designated by the PI, TRD 24 OQ-01). On AWS, RDS automated backups and manual snapshots (KMS-encrypted) replace this procedure. | Must | BR-02, BR-16, OQ-01, D-OWNER-3 | Inspection |
| DEP-097 | A restore drill (the single definition, to which TRD 06 DB-051 and TRD 12 SEC-162 refer; TRD 24 D-77: restore the latest dump or a chosen point in time into a new Neon branch `restore-drill` (on AWS a new RDS instance), run the schema diff test of TRD 20 PGS-016 against it, point a temporary backend at it and check `GET /api/v1/health`, run `run-pipeline --scope all`, compare row counts of `raw_sessions`, `audit_logs` and `alerts` with the source at that time, run `pytest tests/validation -q` on the deployed commit, and record the result in `docs/deployment.md`) shall be performed at the cadence of TRD 03 NFR-025: once before 15 Nov 2026 on the interim stack; on AWS before go-live and every 6 months. | Should | BR-02 | Demo |
| DEP-098 | Backups and dumps shall never be committed to the repository or uploaded as GitHub Actions artifacts. | Must | BR-16, TRD 18 | Inspection |

PITR restore procedure: Neon console → project `echowell` → branch `main` → "Restore" → choose timestamp (UTC) → restore creates a backup branch of the pre-restore state automatically → verify with `SELECT max(received_at) FROM raw_sessions` → redeploy the backend version that matches the restored schema → `run-pipeline --scope all`.

### 4.14 Demo fallback to local server (RSK-12)

| ID | Requirement | Priority | Trace | Verification |
|---|---|---|---|---|
| DEP-090 | If production is not passing DEP-081 by **5 Nov 2026**, the end-of-semester demo shall run on a team laptop using `docker compose --profile demo up -d db backend frontend-prod` with the same commit that is on `main`. | Must | RSK-12, SRC-15 | Demo |
| DEP-091 | The fallback laptop shall reach the dashboard at `http://localhost:3001` and accept device posts at `http://<laptop LAN IP>:8000/api/v1/sessions`; the backend port shall be bound to the LAN interface only for the duration of the demo. | Must | RSK-12, ASM-05 | Demo |
| DEP-092 | The fallback shall be rehearsed end-to-end (device or `curl` post → pipeline → dashboard) at least once before 15 Nov 2026, and the rehearsal steps shall be written in `docs/deployment.md`. | Must | RSK-12 | Demo |
| DEP-093 | The demo shall show the device → cloud path against production (single real or demo check-in, baseline forming) and the full dashboard behaviour (R01–R10, R09 alarm) against staging; it shall never load `test_v0_1` data into production to make the demo richer. | Should | DEP-007, SRC-15 | Demo |

### 4.15 Cost and free-tier notes (current interim stack)

| ID | Requirement | Priority | Trace | Verification |
|---|---|---|---|---|
| DEP-100 | The MVP shall run on free or entry plans: Netlify Free, Render (Hobby workspace; one Starter web service per environment at about USD 7 per month each, and one cron job per environment billed per running second with a minimum of about USD 1 per month each), Neon Free; the expected total is at most USD 20 per month until OQ-07 is resolved. | Should | RSK-07, OQ-07, TRD 22 | Analysis |
| DEP-101 | Usage of each platform (Netlify build minutes, Render month-to-date charges, Neon compute hours and storage) shall be checked weekly by the DevOps owner and recorded in the weekly team status. | Should | RSK-07 | Inspection |
| DEP-102 | If Neon Free compute hours would be exhausted before month end, the uptime check interval (TRD 17) shall be relaxed first, and staging compute shall be suspended second, before any production setting is changed. | Should | RSK-07 | Analysis |

### 4.16 Target production platform: AWS

AWS is the target production platform (D-OWNER-3, SRC-01 "Future AWS Migration"). Cut-over happens when the AWS
budget is approved (OQ-07) and the AWS Business Associate Addendum (BAA) has been accepted for the account. Live
resident data is loaded only on AWS (D-OWNER-4); go-live happens on AWS and nowhere else.

```mermaid
flowchart LR
  Dev[Team 1 device] -- HTTPS TLS1.2+ X-API-Key --> AR
  U[Staff browser] -- HTTPS --> AMP[AWS Amplify Hosting - Next.js]
  AMP -- HTTPS --> AR[AWS App Runner - backend image from ECR]
  AR -- VPC connector, TLS sslmode=require --> RDS[(RDS PostgreSQL 16 - KMS encrypted, private subnets)]
  SM[Secrets Manager] --> AR
  EB[EventBridge Scheduler 02:00 America/Chicago] -- HTTPS X-API-Key pipeline:run --> AR
  AR --> CW[CloudWatch Logs + alarms]
  RDS --> SNAP[Automated backups + snapshots - KMS encrypted]
```

Target configuration (region `us-east-1`, AWS account owned by UND per OQ-07):

| Component | Setting |
|---|---|
| Account | UND-owned AWS account (or UND-managed organization member account); AWS BAA accepted in AWS Artifact before any live data; root account MFA; IAM Identity Center users for team members; CloudTrail enabled in all regions with log bucket encrypted (SSE-KMS). |
| Frontend | AWS Amplify Hosting app connected to `EchoWellApp/echowell`, app root `frontend`, build `npm ci && npm run build`, Node 20; staging app auto-builds branch `main`; production app with auto-build off, deployed only by the release workflow for the chosen `main` commit (D-99); environment variables NEXT_PUBLIC_API_BASE_URL, NEXT_PUBLIC_APP_ENV. |
| Backend | Amazon ECR repository `echowell-backend` (scan on push, KMS encryption); App Runner service `echowell-backend-production` from the same `backend/Dockerfile` image, port 8000, health check HTTP `/api/v1/health`, 1 vCPU / 2 GB, min 1 / max 1 instance, VPC connector to the private subnets of the RDS VPC. |
| Database | Amazon RDS for PostgreSQL 16, `db.t4g.micro` (staging) / `db.t4g.small` (production), storage encrypted with KMS customer-managed key `alias/echowell-rds`, not publicly accessible, private subnets in 2 AZs, parameter `rds.force_ssl = 1`, automated backups 14 days, deletion protection on. |
| Secrets | AWS Secrets Manager secrets `echowell/production/DATABASE_URL`, `echowell/production/DATABASE_MIGRATION_URL`, `echowell/production/JWT_SECRET`, `echowell/production/SENTRY_DSN` (KMS key `alias/echowell-secrets`), injected into App Runner as environment variables with the same names (TRD 21), except `DATABASE_MIGRATION_URL`, which is injected only into the one-off migration task (an ECS task from the same image running `alembic upgrade head` before the App Runner deployment), so the web service never holds it on AWS. |
| Logs and monitoring | CloudWatch Logs (App Runner application + service logs, JSON format unchanged, TRD 17), retention 90 days, KMS-encrypted; CloudWatch alarms on health check failures, 5xx rate and RDS CPU/storage; SNS topic to the DevOps owner's email. |
| Nightly run | EventBridge Scheduler rule `cron(0 2 * * ? *)` with time zone America/Chicago invoking `POST /api/v1/pipeline/run` with an API key of scope `pipeline:run` (alternative: an ECS scheduled task running `python -m backend.jobs.nightly_run`); App Runner has no cron facility. |
| Network | Only App Runner (HTTPS) and Amplify (HTTPS) are public; the RDS security group allows 5432 only from the App Runner VPC connector security group. |

Mapping from the current interim stack:

| Current | AWS target (SRC-01) | Change required |
|---|---|---|
| Netlify site (`frontend/`, `@netlify/plugin-nextjs`) | AWS Amplify Hosting (Next.js SSR) | New Amplify app with base `frontend/`, build `npm run build`; same NEXT_PUBLIC_* variables. No code change. |
| Render web service `echowell-backend-production` (`backend/Dockerfile`) and cron job `echowell-nightly-production` | AWS App Runner from ECR image | Push the same image to ECR; App Runner port 8000 via PORT; health path `/api/v1/health`; nightly run via EventBridge (DEP-116). |
| Neon PostgreSQL 16 | Amazon RDS for PostgreSQL 16 (KMS) | Fresh schema via Alembic (DEP-117); recreate roles `echowell_migrator` / `echowell_app` / `echowell_readonly`; update DATABASE_URL and DATABASE_MIGRATION_URL (DATABASE_READONLY_URL is not set in production, TRD 12 SEC-116). |
| Render environment variables and environment groups / Netlify variables | AWS Secrets Manager + App Runner env | Same variable names (TRD 21). |
| Render logs | CloudWatch Logs | JSON log format unchanged (TRD 17). |
| GitHub Actions deploy verification | GitHub Actions with AWS OIDC role | Smoke tests unchanged; URLs change in Actions variables. |

| ID | Requirement | Priority | Trace | Verification |
|---|---|---|---|---|
| DEP-110 | No application code shall depend on a Netlify-, Render- or Neon-specific SDK or API; platform specifics shall be confined to `netlify.toml`, `render.yaml` and environment variables (`RENDER_GIT_COMMIT` is read only by the `render.yaml` start commands, never by application code). | Must | SRC-01 Future AWS | Inspection |
| DEP-111 | The backend shall read its listening port only from PORT (default 8000) and its database only from DATABASE_URL / DATABASE_MIGRATION_URL / DATABASE_READONLY_URL, so the same image runs on Render, Compose and App Runner. | Must | SRC-01 | Test |
| DEP-112 | The AWS production database shall be an RDS for PostgreSQL 16 instance with storage encryption using a KMS customer-managed key, `rds.force_ssl = 1`, no public access, automated backups of at least 14 days and deletion protection enabled. | Must | D-OWNER-3, BR-16 | Inspection |
| DEP-113 | All AWS production secrets shall be held in AWS Secrets Manager (KMS-encrypted) and injected as environment variables with the names defined in TRD 21; no secret shall be stored in Amplify build settings or in the image. | Must | D-OWNER-3, TRD 12, TRD 21 | Inspection |
| DEP-114 | The AWS BAA shall be accepted for the account, and every AWS service on the live-data path (Amplify, App Runner, ECR, RDS, KMS, Secrets Manager, CloudWatch, EventBridge, SNS) shall be confirmed against the AWS HIPAA Eligible Services Reference before live data is loaded; a service not listed shall be replaced or removed from the live-data path. | Must | D-OWNER-3, D-OWNER-4, RSK-14 | Inspection |
| DEP-115 | Application logs on AWS shall go to CloudWatch Logs with 90-day retention and KMS encryption; CloudWatch alarms shall notify the DevOps owner on health check failure and on a 5xx rate above 5 % over 10 minutes. | Must | D-OWNER-3, TRD 17 | Demo |
| DEP-116 | On AWS the nightly pipeline run shall be triggered by EventBridge Scheduler at 02:00 America/Chicago calling `POST /api/v1/pipeline/run` with an `X-API-Key` of scope `pipeline:run` (accepted alongside admin JWT, contract R18; such a call is recorded as `trigger = nightly` with the once-per-night dedupe, TRD 05 API-065), or by an ECS scheduled task running `python -m backend.jobs.nightly_run`; either way the nightly-missing checks (TRD 17 LOG-111, TRD 03 NFR-103) see a `nightly` run. | Must | contract §7 trigger, SRC-01 | Test |
| DEP-117 | Cut-over from the interim stack to AWS shall follow: (1) provision AWS per the target table; (2) deploy the same `main` commit to Amplify and App Runner; (3) as the RDS master user create the extensions `pgcrypto` and `btree_gist`, set the database `timezone` to `UTC` and create the roles (TRD 20 §4.2–§4.3, PGS-001, D-72), then run `alembic upgrade head` against RDS (one-off migration task); (4) run `bootstrap` and create users and API keys anew (credentials are not migrated); (5) run DEP-081 smoke tests against the AWS URLs; (6) re-point Team 1 devices to the App Runner URL; (7) keep the interim stack read-only for 14 days, then delete the Neon project and the Render services, environment groups and project. Because the interim stack holds only synthetic/test data (DEP-008), no data is migrated; AWS starts empty and receives the first real resident data. | Must | SRC-01, D-OWNER-3 | Demo |

## 5. Assumptions

- ASM-03 Single facility (Demo Facility) in MVP; one Neon project and one Render project serve it.
- ASM-05 Records arrive via HTTPS POST from Team 1 or CSV upload; transport is Team 1's.
- ASM-07 Frozen baselines are never recomputed after freeze; restore + rebuild relies on this.
- RSK-14 Interim hosting providers may not offer a BAA / HIPAA-eligible plan on the tiers used; mitigated by DEP-008 (synthetic/test data only) and the ready AWS path (§4.16).
- ASM-08 Fewer than 25 users and 100 residents: one backend replica and the smallest Neon compute are sufficient.
- Note for lead (TRD-local): the `test_v0_1` seed uses a fixed pipeline as-of `2026-10-30T15:00:00-05:00` via PIPELINE_AS_OF (TRD 21) so the staging resident summary remains 2 / 2 / 0 / 6 (changed, needs attention, learning, usual; TRD 24 D-166) after Oct 30.

## 6. Dependencies

- Team-owned accounts on GitHub (org EchoWellApp), Netlify, Render and Neon (TRD 22; funding OQ-07).
- Backend CLI (`backend/cli.py`) and `/api/v1/health` (TRD 05, TRD 17).
- Alembic migrations including DB roles and grants (TRD 06, TRD 20).
- `test_v0_1` seed files (TRD 14).
- CI workflows `ci.yml`, `deploy-staging.yml`, `deploy-production.yml` (TRD 16).
- Environment variables and templates (TRD 21).

## 7. Acceptance Criteria

- AC-DEP-01 On a laptop with 8 GB RAM and Docker already installed, steps 2–8 of the local procedure produce a dashboard with the Resident list filters "All (10)", "Changed (2)", "Needs attention (2)", "Usual (6)" and R09 "▲ Changed" in under 10 minutes (TRD 03 NFR-087).
- AC-DEP-02 `docker compose exec backend python -m backend.cli seed test_v0_1` with APP_ENV=production exits with code 2 and leaves `raw_sessions` row count unchanged.
- AC-DEP-03 A merge to `main` results, without manual steps, in a Render staging deploy whose health `version` equals the merge SHA and a Netlify staging-site deploy, followed by a green `deploy-staging.yml` run; production is unchanged.
- AC-DEP-04 An approved manual `deploy-production.yml` run for a `main` commit results in production health `version` equal to that SHA, a green run and tag `vX.Y.Z`; a merge to `main` alone never changes production.
- AC-DEP-05 Production `raw_sessions` contains zero rows linked to `ingest_batches.source = 'seed'`.
- AC-DEP-06 A deliberately failing healthcheck deployment on staging leaves the previous deployment serving requests (verified by `version`).
- AC-DEP-07 Rollback rehearsal: previous frontend and backend restored within 10 minutes (DEP-085).
- AC-DEP-08 Restore drill completed and documented once before 15 Nov 2026 with matching `raw_sessions` and `alerts` row counts.
- AC-DEP-09 Demo fallback rehearsal documented before 15 Nov 2026; a `curl` POST to the laptop appears on the dashboard after pipeline processing.
- AC-DEP-11 The first real resident record is ingested on AWS only, after a completed cut-over (DEP-117) with DEP-112 to DEP-114 verified; the interim Neon project contains no resident_code outside `R01`–`R10` (test seed) and `T`-prefixed demo IDs.
- AC-DEP-10 `grep -r` over `netlify.toml`, `render.yaml`, `docker-compose.yml` and the Dockerfiles finds no production secret and no hostname containing `neon.tech`.

## 8. Implementation Notes

- Paths to create in Phase 14A: `/netlify.toml`, `/render.yaml`, `/backend/Dockerfile`, `/frontend/Dockerfile`, `/.dockerignore`, `/docker-compose.yml` (replace the current stub `version: "3"`; the top-level `version` key is obsolete in Compose v2 and must be removed), `/alembic.ini` (created in Phase 3 and kept, TRD 24 D-90), `/backend/cli.py`, `/tests/smoke/`, `/.env.example`, `/.env.development.example`, `/.env.production.example`, `/docs/deployment.md`, `/docs/reports/DEPLOYMENT_CONFIGURATION_GUIDE.md` (reports folder of TRD 24 D-21).
- The backend must be started from the repository root (module path `backend.main:app`, and `analytics` imported as a top-level package). In the Dockerfile set `WORKDIR /app` and copy `backend/` to `/app/backend`, `analytics/` to `/app/analytics`; add `ENV PYTHONPATH=/app`.
- psycopg 3 server-side prepared statements are disabled in every environment by the one engine factory of TRD 05 API-125 (`connect_args={"prepare_threshold": None}`): required behind the Neon pooler (PgBouncer transaction mode) and after a schema reset under a running backend (D-71, D-73).
- Normalize `postgres://` and `postgresql://` URLs to `postgresql+psycopg://` in settings (TRD 21) because Neon and Render Postgres hand out the former.
- `backend/requirements.txt` currently lists `psycopg2-binary`; replace with `psycopg[binary]==3.2.*` to match the contract pin (psycopg 3.x).
- Render does not run a quoted `sh -c '...'` Docker command as written: the first deploy from the Blueprint (Dec 19, 2026) exited 127 with the whole quoted string reported as a command name. So no `render.yaml` command relies on shell quoting: web services use the image `CMD` (whose `sh -c` expands `$PORT`), cron jobs run `python -m backend.jobs.nightly_run`, and the backend reads `RENDER_GIT_COMMIT` itself when `GIT_SHA` is unset (TRD 21 §4.2).
- Render pre-deploy commands, Shell and SSH need a paid instance type; the Free instance type also spins down when idle (DEP-042).
- Netlify's `ignore` command runs inside the base directory, therefore paths are relative to `frontend/`.
- Never put `NEXT_PUBLIC_API_BASE_URL` for production in `netlify.toml` (it differs per context and is configured in the Netlify UI); `NEXT_PUBLIC_APP_ENV` is safe in `netlify.toml`.
- `backend/jobs/nightly_run.py` must take the transaction-scoped nightly advisory lock of TRD 06 DB-021 (d) before inserting the nightly `pipeline_runs` row so the two cron firings (07:00 and 08:00 UTC) or a manual re-run cannot start two nightly runs for the same local date.

## 9. Open Questions

- OQ-01 Data retention architecture — determines where weekly dumps may be stored and for how long (DEP-096).
- OQ-07 AWS budget approval timing and account ownership (UND IT) — determines when §4.16 is executed, plan upgrades on the interim stack and the custom domain.
- OQ-15 Store-and-forward after network outage — a backend outage during a deploy loses device posts unless Team 1 retries; deploys to production should avoid the 08:00–20:00 facility-local window until OQ-15 is closed.
- OQ-17 Demo Facility site access windows — affects when a device can be re-pointed to the fallback laptop (DEP-091).

## Revision History

| Version | Date | Description | Author |
|---|---|---|---|
| 0.1 | 18 Oct 2026 | Initial generation from TRD_Generation_Prompt.md | — |
| 0.1 | 18 Oct 2026 | Cross-TRD consistency review | — |
| 0.2 | 19 Oct 2026 | Phase 1 validation fixes (F-01, F-03, F-04, F-13, F-14, F-15, F-16, F-17, F-23, F-48, F-49) | — |
| 0.3 | 19 Oct 2026 | Phase 1 round-2 fixes (R2-02, R2-03, R2-05, R2-10, R2-25) | — |
| 0.4 | 19 Oct 2026 | Phase 1 round-3 fixes (R3-01, R3-02, R3-07) | — |
| 0.5 | 19 Oct 2026 | Phase 1 round-4 fixes (R4-01, R4-02, R4-03, R4-06) | — |
| 0.6 | 19 Oct 2026 | Phase 1 round-5 fixes (R5-01, R5-06, R5-07, R5-10, R5-11) | — |
| 0.7 | 19 Oct 2026 | Phase 1 round-6 fixes (R6-02) | — |
| 0.9 | 19 Oct 2026 | Phase 1 round-8 minor fixes (R8-06) | — |
| 0.10 | 20 Oct 2026 | PR #2 backlog consistency fixes (§4.8 bootstrap (D-85), create-user/create-api-key/revoke-api-key refusals (D-86), export-openapi (D-89); DEP-047 NIGHTLY_RUN_HOUR_LOCAL; DEP-075 syntax; DEP-080/DEP-081 redirect and TLS checks; DEP-096 OQ-01 interim; DEP-097 single drill (D-77); guide path; alembic.ini Phase 3 (D-90)) | — |
| 0.11 | 21 Oct 2026 | PR #2 review: branching (D-99) and PR structure (D-100) | — |
| 0.12 | 23 Oct 2026 | PR #3 review (checkpoint 1 Q-10): one uvicorn command with `--proxy-headers --forwarded-allow-ips="*"` in DEP-022 (image default), DEP-040 (Railway start command), §4.5 step 2 and the `railway.toml` outline, matching TRD 05 API-001 and API-103 | — |
| 0.13 | 26 Oct 2026 | Wireframe v0.2 (SRC-21; TRD 24 D-108 to D-114): DEP-016 Resident list filter counts and order; DEP-080 (d) summary counts 2 / 2 / 0 / 6; local procedure step 6 and 8, release step 6, AC-DEP-01 | — |
| 0.14 | 27 Oct 2026 | Checkpoint 3 review (GitHub PR #17, Q-1): DEP-064 lock is transaction-scoped (TRD 24 D-120) | — |
| 0.15 | 4 Nov 2026 | Backend host Railway → Render (TRD 24 D-153): §2, §4.1 topology, DEP-003/004/009/020/033/035, §4.5 rewritten for Render (web services, cron jobs, environment groups, `render.yaml` Blueprint), DEP-040–046/048, DEP-065, DEP-075, §4.9–4.10, §4.12 rollback, DEP-100/101/110/111/117, AC-DEP-03/10, §8 | — |
| 0.16 | 5 Nov 2026 | PR #30 review (TRD 24 D-154..D-158): existing `echowell-api` is the staging web service; production created later in the same region; region `ohio` (US East); Starter tier; confirmed Render rollback and health-check behaviour | — |
| 0.17 | 7 Nov 2026 | Checkpoint 8 review (GitHub PR #31, Q-7, Q-8; TRD 24 D-165, D-166): §4.10 verifies the commit before approval is asked for; §5 note: resident summary 2 / 2 / 0 / 6 | — |
| 0.18 | 12 Nov 2026 | Checkpoint 9 review follow-up, docs-only alignment with the deployed system (GitHub PR #32): Deployment status note: interim deployment complete, verification in Block 5; hosted-URL GitHub variables still to be set (TRD 24 D-180) | — |
