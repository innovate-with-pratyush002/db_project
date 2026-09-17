# db-analyzer

> **AI-Assisted Database Performance & Scalability Analyzer for Python + PostgreSQL Applications**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg?logo=fastapi)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Next.js-14+-black.svg?logo=next.js)](https://nextjs.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16+-336791.svg?logo=postgresql)](https://www.postgresql.org/)
[![Python](https://img.shields.io/badge/Python-3.12+-3776AB.svg?logo=python)](https://www.python.org/)

---

## 📌 Overview

**`db-analyzer`** is a developer tool designed to diagnose and resolve performance bottlenecks, anti-patterns, and scalability hazards in Python applications backed by PostgreSQL.

Modern ORMs (SQLAlchemy, Django ORM, Tortoise) make database interactions effortless, but frequently conceal severe performance anti-patterns: silent N+1 query loops, sequential table scans, missing composite indexes, and lock contention inside uncommitted transactions.

`db-analyzer` couples **deterministic query plan analysis** (`EXPLAIN (FORMAT JSON, ANALYZE, BUFFERS)`), **AST query normalization**, and **LLM remediation** (Gemini / Claude / OpenAI) to provide actionable index suggestions, architectural explanations, and copy-paste code patches.

---

## 🏛️ Architecture Overview

```text
                      Target Python Application
                   (SQLAlchemy / asyncpg / Django)
                                  │
                 Captured Telemetry (Zero-Crash SDK)
                                  ▼
      +-------------------------------------------------------+
      |                   db-analyzer CLI                     |
      |   (init, start interceptor, trigger analysis, report) |
      +-------------------------------------------------------+
                                  │
                          HTTP / REST API
                                  ▼
+---------------------------------------------------------------------------------+
|                                 Backend                                         |
|                          (FastAPI Analyzer Engine)                              |
|                                                                                 |
|   ┌─────────────────────────────────────────────────────────────────────────┐   |
|   │ 1. AST Query Normalization & Fingerprinting (sqlparse / sqlglot)        │   |
|   │ 2. Deterministic Rule Detectors:                                        │   |
|   │    ├── N+1 Query Loops & Repeated Patterns                              │   |
|   │    ├── Sequential Scans & Missing Indexes                               │   |
|   │    ├── Expensive Joins, Cartesian Products & Sort Spills                │   |
|   │    ├── Excessive Fetch & High-Volume Unpaged Reads                      │   |
|   │    └── Transaction Duration & Concurrency Locks                         │   |
|   │ 3. Scalability Risk Engine & Health Score Calculator (0 - 100)          │   |
|   │ 4. LLM Explanation & Remediation Engine (Gemini / Anthropic / OpenAI)   │   |
|   └─────────────────────────────────────────────────────────────────────────┘   |
|            │                                              │                     |
+────────────┼──────────────────────────────────────────────┼─────────────────────+
             │                                              │
             ▼                                              ▼ (Read-Only EXPLAIN)
   ┌───────────────────┐                         ┌───────────────────┐
   │    Internal DB    │                         │  Target Database  │
   │  (PostgreSQL 16)  │                         │ (Application DB   │
   │ Stores Findings & │                         │  Plan Extraction) │
   │   Analysis Runs   │                         └───────────────────┘
   └───────────────────┘                                    
             │                                              
             ▼ 
+-------------------------------------------------------+   
|                   Frontend Dashboard                  |   
|                 (Next.js 14 + Tailwind)               |   
|   - Database Health Score Trajectory (Recharts Gauge) |   
|   - Interactive Finding Details & PrismJS Code Fixes  |
|   - Normalized Queries Table, Sorting & Plan Viewer   |
|   - Before vs. After Optimization Benchmarking        |
+-------------------------------------------------------+
```

---

## 💻 Local Setup & Run Guide

> [!NOTE]
> **Notice:** This guide is for local development and testing. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for production deployment workflows, key rotation, and the security checklist.

### 1. Prerequisites

Ensure the following tools are installed on your host system:
- **Docker** (v24.0+) & **Docker Compose** (v2.20+)
- **Python** 3.12 or 3.13
- **Node.js** 18+ (Node 20 recommended) & `npm`
- **Git**

---

### 2. Step-by-Step Local Setup

#### Step 2.1: Clone the Repository & Configure `.env`

```bash
git clone https://github.com/your-org/db-analyzer.git
cd db-analyzer

# Copy environment template
cp .env.example .env
```

Open `.env` in your editor. Here are the core variables explained:

- `ENVIRONMENT`: Set to `development` for local testing.
- `ANALYZER_DB_PASSWORD`: Password for the internal metadata PostgreSQL container (`analyzer_dev_password`).
- `JWT_SECRET_KEY`: Random 32+ character secret for JWT session signing.
- `DB_ENCRYPTION_KEY`: 32-byte Fernet key encrypting target database passwords at rest.
  *(A default dev key is preconfigured in `.env.example`).*
- `LLM_API_KEY`: *(Optional)* Your Google Gemini or OpenAI API key for AI explanations. If left empty, heuristic explanations are generated.
- `NEXT_PUBLIC_API_URL`: Backend URL for the dashboard UI (`http://localhost:8000/api/v1`).

---

#### Step 2.2: Launch the Stack via Docker Compose

Run the multi-container stack from the `docker/` directory:

```bash
cd docker
docker compose up --build -d
```

This starts all three services in isolated bridge networking:
1. **`analyzer-db`**: PostgreSQL 16 internal metadata database on port `5432`.
2. **`analyzer-api`**: FastAPI backend engine on port `8000`. Database migrations (`alembic upgrade head`) execute automatically upon container startup.
3. **`dashboard`**: Next.js 14 web application on port `3000`.

To inspect service health:
```bash
docker compose ps
```

---

#### Step 2.3: Database Migrations (Manual Verification)

Migrations run automatically via the `docker-compose.yml` startup command. If you ever need to apply migrations manually:

```bash
# Inside the running container:
docker compose exec analyzer-api alembic upgrade head

# Or from your local host with local Python environment:
cd backend
alembic upgrade head
```

---
#### Step 2.4: Install the CLI

Install the Typer-based CLI in editable mode within your Python virtual environment:

```bash
# Return to project root
cd ..

# Install CLI in editable mode
pip install -e ./cli

# Verify installation
db-analyzer --help
```

---

### 3. Quickstart: Analyze Database Performance (Primary Flow)

`db-analyzer` is designed for zero-friction developer usage: bootstrap your project, configure read-only database credentials, trigger analysis, and view reports via instant magic links—no manual API key handling or dashboard sign-ups required.

#### Step 3.1: Initialize Your Project

Inside your application repository root, run:

```bash
db-analyzer init
```

What this does automatically:
1. Prompts for your project name (defaults to current directory).
2. Registers the project silently with the backend.
3. Generates a local `.db-analyzer/` folder containing:
   - `config.yaml`: Human-editable configuration for your target PostgreSQL connection.
   - `.credentials`: Machine-managed `project_id` and API key (never manually edited).
4. Automatically adds `.db-analyzer/.credentials` and `config.yaml` to your `.gitignore`.

#### Step 3.2: Configure Your Target Database

Open `.db-analyzer/config.yaml` and fill in your application database connection details:

```yaml
# .db-analyzer/config.yaml
target_database:
  host: "localhost"
  port: 5432
  database: "my_app_production"
  username: "readonly_user"
  password: "your_database_password"

project:
  name: "my-app"
```

> [!TIP]
> We recommend providing read-only PostgreSQL credentials. `db-analyzer` only inspects metadata and runs non-destructive `EXPLAIN` queries.

#### Step 3.3: Run Performance Analysis

Execute:

```bash
db-analyzer start
```

The CLI will:
1. Check that placeholder values in `config.yaml` have been replaced.
2. Transmit target database credentials over HTTPS to the backend for Fernet encryption at rest.
3. Run AST query inspections, N+1 detection, sequential scan checks, and concurrency analysis with a live progress spinner.
4. Output the performance summary and an unauthenticated magic-link report URL:

```text
========================================
Database Performance Analysis
========================================
Queries Analyzed: 142
HIGH      2
MEDIUM    5
LOW       3
HEALTHY   132
----------------------------------------
Analysis completed.

View detailed report:
http://localhost:3000/report/run_9842?token=eyJhbGciOi...
```

#### Step 3.4: View the Magic-Link Report

Open the printed URL in any browser:
- **Zero Login Required**: Access the complete single-run diagnostic report without entering a password or session cookie.
- **Visual Analytics**: Interactive health score gauge (0–100), severity-graded findings, AST execution plan telemetry, AI-generated explanations, and syntax-highlighted code patches.
- **Secure by Default**: Magic-link tokens are signed with a dedicated secret (`REPORT_LINK_SECRET`), scoped strictly to read-only viewing of that specific run, and expire after 24 hours.

---

### 4. SDK Integration: Continuous Query Capture (Optional)

Install the `db_analyzer_sdk` in your application virtual environment for continuous runtime query capture:

```bash
pip install -e ./sdk
```

Add the zero-overhead interceptor to your app's database initialization code:

```python
# app.py
from db_analyzer_sdk import init_analyzer
from sqlalchemy import create_engine, text

# 1. Initialize query capture (reads local .db-analyzer/.credentials automatically)
init_analyzer()

# 2. Run application queries as usual
engine = create_engine("postgresql+psycopg2://user:pass@localhost:5432/app_db")
with engine.connect() as conn:
    rows = conn.execute(text("SELECT * FROM users WHERE active = true")).fetchall()
    print(f"Retrieved {len(rows)} items. Telemetry buffered and sent in background.")
```

---

### 5. Full Dashboard Access (Secondary / Team Leads)

For team leads, DevOps, and project owners who require persistent multi-project management, longitudinal health trends, and team alert configuration:

1. Open [http://localhost:3000](http://localhost:3000) or navigate to [http://localhost:3000/login](http://localhost:3000/login).
2. **Default Development Credentials**:
   - **Email**: `admin@example.com`
   - **Password**: `adminpassword`
   - Or register a new account via the UI or REST API:
     ```bash
     curl -X POST http://localhost:8000/api/v1/auth/register \
       -H "Content-Type: application/json" \
       -d '{"email": "dev@example.com", "password": "SecurePassword123!"}'
     ```
3. Explore the **Dashboard**:
   - Longitudinal health trend graphs across historical runs.
   - Before vs. After optimization benchmarks.
   - Project settings and team access controls.

---

### 6. Running Tests

The test suites are organized by domain to ensure isolated dependency boundaries:

#### 1. Backend Unit & Integration Tests (Inside Container or Locally)
Runs all 158 core backend tests (detectors, AST analyzer, AI explanation, auth, database). No CLI or Typer dependencies are required:
```bash
# Inside running container:
docker compose exec analyzer-api pytest tests/

# Or locally from backend/ directory:
cd backend
pytest --cov=app.detectors --cov=app.services --cov=app.analyzer --cov=app.ai --cov-report=term-missing tests/ -q
```

#### 2. CLI Unit Tests
Runs CLI command parsing, configuration, and git-tracking tests with Typer:
```bash
cd cli
pytest tests/
```

#### 3. SDK Tests
Runs SQLAlchemy interception, asyncpg proxy, and telemetry resilience tests:
```bash
cd sdk
pytest tests/
```

#### 4. Frontend Tests & Type Checking
```bash
cd frontend
npm run type-check  # Strict TypeScript compilation
npm test            # Unit tests (API client, route middleware, and component telemetry)
npm run build       # Standalone production build
```

#### 5. Cross-Layer End-to-End Integration Tests (`tests/e2e/`)
Spans the full lifecycle (`db-analyzer init` -> git untracked status verification -> `db-analyzer start` -> backend execution -> magic-link report authorization & security boundaries):

```bash
# Option A: Run in an isolated container against the Compose stack
docker compose --env-file .env -f docker/docker-compose.yml -f docker/docker-compose.test.yml run --rm test-e2e

# Option B: Run locally
pip install -r tests/e2e/requirements.txt
pytest tests/e2e/
```

---

### 7. Troubleshooting Common Issues

| Issue | Root Cause | Solution |
| :--- | :--- | :--- |
| **Port Conflict: Port 5432 already in use** | A local PostgreSQL instance is already running on the host. | Update `ANALYZER_DB_PORT=5433` in `.env` or stop host Postgres (`sudo systemctl stop postgresql`). |
| **Port Conflict: Port 3000 or 8000 busy** | Existing Node or Python processes running. | Change `FRONTEND_PORT=3001` or `BACKEND_PORT=8001` in `.env`. |
| **`Database connection timeout during plan EXPLAIN`** | Target DB connection parameters incorrect or firewall blocking. | Verify host/port/user in `/dashboard/settings`. Target database only requires read-only permissions. |
| **`401 Unauthorized` during CLI commands** | Missing or rotated API key. | Run `db-analyzer init` to update key or regenerate key in `/dashboard/settings`. |
| **`CRITICAL SECURITY ERROR: Database encryption key is missing`** | `DB_ENCRYPTION_KEY` unset in `.env`. | Run `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` and set value in `.env`. |

---

## 🔒 Security Architecture

- **Zero-Plaintext Credentials**: Target database passwords are encrypted at rest with AES-128-CBC Fernet. The client dashboard displays strictly masked credentials.
- **SQL Injection Prevention**: All queries use SQLAlchemy ORM parameter binding or asyncpg `$1` positional bind parameters.
- **In-Memory JWT & httpOnly Cookies**: Access tokens are kept in memory to mitigate XSS; refresh tokens rotate inside strict `httpOnly` cookies.
- **Production Hardening**: Enforces HTTPS with `301 Moved Permanently`, Strict-Transport-Security (HSTS), and non-root container users (UID 1001).

For complete production deployment instructions, refer to **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**.

---

## 📄 License

Distributed under the [MIT License](LICENSE).
