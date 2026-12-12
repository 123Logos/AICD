# AICD — AI-Empowered Career Development and Interview Coaching Platform

[中文版 (README_CN.md)](README_CN.md)

A decoupled frontend/backend career development platform for university AI and CS students, teachers, and school administrators. It integrates student capability profiles, A4 resume editing & AI polishing, external PDF resume import, a job library with explainable person–job matching, standardized skill assessments, text/voice mock interviews, and a teacher learning analytics dashboard.

> **Current Stage: Beta Testing**
> Core MVP functionality (7 modules, 23 database tables, 28 Alembic migrations, 34 ADRs) is implemented, tested, and verified on both local Windows setups and production Docker deployment. Beta focuses on real-user validation, stability, UX refinement, and security hardening ahead of v1.0. For verified status and known gaps, see [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

---

## Available Features (Beta)

| Module | Key Capabilities | Visible To |
|---|---|---|
| **Workspace (`/dashboard`)** | Role-aware overview cards, quick module entries, and a "Join a class" invitation banner for unaffiliated students | All signed-in roles |
| **Resume Workspace (`/resume`)** | Multi-profile management (up to 20), 6-group profile data, real-time A4 preview & inline editing, template generation, version history & structural diff, job-tailored customization, BYOK AI polish, external PDF import (text layer + local RapidOCR fallback), pre-export privacy check, PDF export, recycle bin | All signed-in roles |
| **Job Library (`/jobs`)** | Job posting, draft/review/publish workflow, recycle bin, BYOK JD skill extraction, explainable person–job matching & per-requirement status | All signed-in roles |
| **Skills Assessment (`/assessment`)** | 50-question standardized bank (`v2`, 5 skills), rule-based scoring, capability tags (`verified` / `pending` / `improving`), AI/template profile summary | All signed-in roles |
| **Mock Interview (`/interviews`)** | Turn-based text interviews and turn-based voice interviews (browser `MediaRecorder` + direct ASR/TTS, zero server-side audio storage) with visible AI fallback | All signed-in roles |
| **Learning Dashboard (`/teacher`)** | Read-only class capability tag distribution & job-skill coverage overview (no PII/resume body), downloadable resume list, single PDF export & async batch ZIP export with audit logs | `teacher`, `school_admin`, `platform_admin` |
| **Organization Management (`/organization`)** | Organization overview, member list, role assignment, revocable invitation codes (with redemption tracking), and immutable audit logs | `teacher`, `school_admin`, `platform_admin` |

---

## Quick Start (Local Development — Windows)

Prerequisites (install once):
- [Node.js](https://nodejs.org/en) 22+ (includes `npm`)
- [uv](https://docs.astral.sh/uv/) (Python 3.13 package manager)
- Local MySQL 8.0+ running on `127.0.0.1:3306`
- Databases created once:

```sql
CREATE DATABASE IF NOT EXISTS resume_mvp_dev  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS resume_mvp_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

1. Copy the environment template and set `DATABASE_URL` in `.env`:

```powershell
Copy-Item .env.example .env
```

2. **One-click start (recommended on Windows, no admin privileges required)**:
   Double-click `start.bat` in the repository root (or run `powershell -NoProfile -ExecutionPolicy Bypass -File .\start-local.ps1`).

   It checks dependencies, runs `uv run alembic upgrade head`, starts the FastAPI backend (`:8000`) and Vite frontend (`:5173`), waits for health checks, and opens the browser.
   - **Redis is optional locally (`ADR-034`)**: when `REDIS_URL` is omitted in `development`, async tasks (PDF import & batch export) automatically run in-process with the same 202 + polling UX.

3. **Manual startup (Windows / macOS / Linux)**:

```powershell
# Backend (export DATABASE_URL first because alembic/env.py reads process env)
uv venv --python 3.13
uv sync
$env:DATABASE_URL = (Get-Content .env | Where-Object { $_ -match '^DATABASE_URL=' }) -replace '^DATABASE_URL=', ''
uv run alembic upgrade head
uv run uvicorn app.main:app --reload

# Frontend (in another terminal)
cd frontend
npm install
npm run dev
```

| Entry Point | Local Address |
|---|---|
| Web UI | http://localhost:5173 |
| Health Check | http://127.0.0.1:8000/api/v1/health |
| OpenAPI Docs | http://127.0.0.1:8000/docs |

---

## Beta Tester Guide

### Accessing the Test Environment
- **Local testing**: follow the Quick Start steps above and register a student account directly on the UI.
- **Hosted / LAN Beta**: obtain the Beta URL and any teacher/admin/invitation credentials directly from the project maintainer (credentials are never published in this repository).

### Using AI Features (BYOK)
AI capabilities use a **Bring Your Own Key (BYOK)** architecture (`ADR-009`):
1. Open the **Account** drawer (top-right) → **Settings** → **AI Key** and paste your DeepSeek API Key.
2. The key stays only in browser `sessionStorage` (cleared when the tab closes) and is forwarded only to strictly allowlisted endpoints (`frontend/src/api/client.ts`). The server never persists or logs your key.
3. **Expected behavior without an AI key**: template resume generation, profile editing, job browsing, assessments, and exports work normally without a key. AI-enhanced features either prompt you to configure a key or visibly fall back to local template/keyword logic.

### Known Beta Limitations & Expected Behaviors
- **Resume preview vs. saving**: inline edits on the A4 paper update local state immediately; click **Save changes** to persist to the database.
- **A4 single-page guidance**: content exceeding one A4 page is not truncated or shrunk; a dashed warning line appears in preview, and PDF export paginates cleanly without splitting paragraphs.
- **Assessment length**: a single `v2` assessment currently serves all 50 questions (sampling & difficulty tiers are planned for post-Beta).
- **Voice interview**: turn-based recording + transcription (not real-time WebRTC calling); audio is discarded immediately after transcription and not stored for playback.
- **Browser/OS notes**: responsive web supports desktop (1280px+) and mobile (375px+); Safari/iOS `MediaRecorder` compatibility is still pending full device-matrix verification.
- **Teacher skill confirmation**: backend API (`POST /teacher/skills/confirm`) is ready, while its dedicated UI screen is scheduled for post-Beta.

### Reporting Issues
When submitting a Beta bug report (or GitHub Issue), please include:
1. **Role & environment**: role (`student`/`teacher`/`school_admin`), browser, device/viewport width (e.g., mobile 375px vs desktop 1280px).
2. **Steps to reproduce**: exact page and sequence of actions.
3. **Expected vs. actual behavior**: screenshot or error message shown on screen.
4. **Diagnostics**: `request_id` from the API error payload (if available) and whether an AI key was configured.

For the full bug report template, see [docs/TESTING.md](docs/TESTING.md).

---

## Production Deployment (Docker Compose)

Production deployment via `docker-compose.prod.yml` (6 services: `db`, `redis`, `web`, `worker-ocr`, `worker-pdf`, `frontend`) has been verified on Ubuntu 22.04 ECS (`ADR-008`). For full configuration variables, Redis/ARQ workers, and operations runbooks, see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

### 1. Required `.env` Settings
Set strong values before starting (`production` fails fast on startup if missing or weak):
- `MYSQL_PASSWORD`, `MYSQL_DATABASE` (and optional `MYSQL_USER`)
- `JWT_SECRET_KEY` (at least 32 random characters; e.g., `openssl rand -hex 32`)
- `PUBLIC_ORIGIN` (e.g., `https://career.example.com`)
- Optional tuning for small hosts (2 vCPU / 4 GiB): `WORKER_PDF_MAX_JOBS=1`, `WORKER_OCR_MAX_JOBS=2`, `APT_MIRROR` (defaults to `deb.debian.org`).

### 2. Build & Start

```bash
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml ps
```

### 3. Volume Permissions (`task-temp` / `task-downloads`)
New named volumes automatically inherit `appuser` (uid `10001`) ownership from `Dockerfile.backend`. If upgrading from older root-owned volumes, fix ownership once:

```bash
docker compose -f docker-compose.prod.yml run --rm --no-deps --user root web \
  sh -c "chown -R 10001:10001 /app/temp /app/downloads"
```

### 4. Acceptance Checks

```bash
curl -fsS http://127.0.0.1/api/v1/health
docker compose -f docker-compose.prod.yml exec redis redis-cli ping
docker compose -f docker-compose.prod.yml exec web sh -c 'command -v chromium'
docker compose -f docker-compose.prod.yml exec worker-pdf sh -c 'command -v chromium'
```

> Never commit real `.env` files, secrets, database dumps, or test account passwords. Organization creation and privileged role seeding use local ops scripts (`scripts/seed_organization.py`), not public HTTP endpoints.

---

## Documentation Index

Each topic has a single authoritative source (ordered by governance priority):

| Document | Responsibility |
|---|---|
| [AGENTS.md](AGENTS.md) | Agent charter, permissions, information priority, and lean engineering workflow |
| [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) | Verified current implementation status, Beta known issues, tech debt, and exit checklist |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Beta priorities, v1.0 roadmap, and release criteria |
| [docs/adr/](docs/adr/README.md) | Architecture Decision Records (ADR-001 through ADR-034) |
| [docs/PRD.md](docs/PRD.md) | Product goals, user roles, functional requirements, and AI governance |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Tech stack, repository layout, local/production runtime, and security design |
| [docs/API.md](docs/API.md) | Current REST API contracts, response envelope, error codes, and permissions |
| [docs/DATABASE.md](docs/DATABASE.md) | Current 23-table schema, state constraints, and Alembic migration rules |
| [docs/TESTING.md](docs/TESTING.md) | Test architecture, layered verification commands, bug template, and quality gates |
| [docs/FRONTEND_DESIGN.md](docs/FRONTEND_DESIGN.md) | Frontend design rules (copy, layout, tokens, motion, accessibility) and gates |
| [docs/MVP_SCOPE.md](docs/MVP_SCOPE.md) | Historical Phase 1 scope baseline (completed; retained for traceability) |
| [docs/archive/](docs/archive/) | Archived Phase 1/2 logs, handoffs, and original product concept |

## Disclaimer

> This project is developed with AI assistance under human supervision.
