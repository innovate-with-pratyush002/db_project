# db-analyzer

> **AI-Assisted Database Performance & Scalability Analyzer for Python + PostgreSQL Applications**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111+-009688.svg?logo=fastapi)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Next.js-14+-black.svg?logo=next.js)](https://nextjs.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16+-336791.svg?logo=postgresql)](https://www.postgresql.org/)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB.svg?logo=python)](https://www.python.org/)

---

## 📌 Overview

**`db-analyzer`** is a production-grade developer tool built to diagnose and resolve performance bottlenecks and scalability hazards in Python applications backed by PostgreSQL. 

Modern ORMs (SQLAlchemy, Django ORM, Tortoise) make database interactions effortless, but frequently conceal severe anti-patterns: silent N+1 query loops, unindexed filtering on large tables, lock contention inside long transactions, and memory-exhausting sequential fetches.

`db-analyzer` couples **deterministic query plan analysis** (`EXPLAIN (FORMAT JSON)`) and **AST code parsing** with **LLM-driven explanation and patch generation**, giving engineering teams actionable recommendations, safe index proposals, and code-level remediation diffs.

---

## 🏛️ System Architecture

```text
+---------------------------------------------------------------------------------+
|                                  db-analyzer                                    |
|              AI-Assisted Database Performance & Scalability Analyzer            |
+---------------------------------------------------------------------------------+

                      Target Python Application
                   (SQLAlchemy / asyncpg / Django)
                                  │
                  Captured Queries & Stack Traces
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
|   │ 1. Query Normalization & Fingerprinting (sqlparse / AST)                │   |
|   │ 2. Deterministic Rule Detectors:                                        │   |
|   │    ├── N+1 Query Loops & Repeated Patterns                              │   |
|   │    ├── Sequential Scans & Missing Indexes                               │   |
|   │    ├── Expensive Joins, Cartesian Products & Large Sort Spills          │   |
|   │    ├── Excessive Fetch & High-Volume Unpaged Reads                      │   |
|   │    └── Transaction Duration & Lock / Deadlock Contention                │   |
|   │ 3. Scalability Risk Engine & Health Score Calculator (0 - 100)          │   |
|   │ 4. LLM Explanation & Remediation Engine (Gemini / Anthropic / OpenAI)   │   |
|   └─────────────────────────────────────────────────────────────────────────┘   |
|            │                                              │                     |
+────────────┼──────────────────────────────────────────────┼─────────────────────+
             │                                              │
             ▼                                              ▼
   ┌───────────────────┐                         ┌───────────────────┐
   │    Internal DB    │                         │  Target Database  │
   │  (PostgreSQL 16)  │                         │ (Read-Only EXPLAIN│
   │ Stores Findings & │                         │  Plan Extraction) │
   │   Analysis Runs   │                         └───────────────────┘
   └───────────────────┘                                    
             │                                              
             ▼ Query & Status                               
+-------------------------------------------------------+   
|                   Frontend Dashboard                  |   
|                 (Next.js 14 + Tailwind)               |   
|   - Database Health Score (A to F rating)             |   
|   - Interactive Finding Details & Remediation Diffs   |
|   - Query Timeline, Frequency Breakdown & Plan Trees  |
+-------------------------------------------------------+
```

---

## 🚀 Key Features & Detectors

| Detector | What It Detects | Deterministic vs LLM |
| :--- | :--- | :--- |
| **N+1 Query Detector** | Iterative single-row queries inside loops via query fingerprinting and stack-trace analysis. | Deterministic pattern match + LLM fix suggestion |
| **Missing Index & Seq Scan** | `Seq Scan` on tables exceeding row/cost thresholds and filters on non-indexed columns. | `EXPLAIN` node analysis + `CREATE INDEX CONCURRENTLY` generator |
| **Expensive Joins & Spills** | Hash joins spilling to disk, Cartesian cross joins, and costly nested loops. | Plan tree cost evaluation + query restructuring advice |
| **Transaction & Lock Risk** | Idle-in-transaction connections, long-running lock holders, and unsafe migration locks. | Postgres lock tree analysis + concurrency guidance |
| **Scalability Health Score** | Composite rating (0–100) assessing total database risk before traffic surges or deploys. | Weighted aggregation algorithm |
| **AI Explanation Generator** | Plain-English analysis with actionable ORM query fixes and migration scripts. | LLM contextual remediation |

---

## 📁 Monorepo Directory Structure

```text
db-analyzer/
├── .github/              # GitHub Actions workflows and CI configurations
├── backend/              # FastAPI core service, query interceptors, detectors, AI engine
├── cli/                  # Python CLI tool (Typer-based) for local dev execution and reports
├── docker/               # Docker Compose and service Dockerfiles
├── docs/                 # Architectural specifications, detector manuals, and API docs
├── frontend/             # Next.js 14 dashboard for visual findings and query timelines
├── .env.example          # Environment variable template (no hardcoded secrets)
├── .gitignore            # Git exclusion rules for Python, Node, Docker, IDEs, and env files
├── CONTRIBUTING.md       # Contribution guidelines and secret management rules
├── LICENSE               # MIT Open Source License
├── README.md             # Project overview and documentation
└── SECURITY.md           # Vulnerability disclosure policy and secure execution guide
```

---

## 🛠️ How to Run Locally

### Prerequisites
- **Docker** and **Docker Compose** (v2.20+)
- **Python 3.11+**
- **Node.js 18+** & `npm` / `pnpm`
- **PostgreSQL 16** (or run via Docker)

### 1. Clone & Configure Environment

```bash
git clone https://github.com/your-org/db-analyzer.git
cd db-analyzer

# Copy environment template
cp .env.example .env

# Edit .env with your local credentials and AI provider key
```

> ⚠️ **CRITICAL:** Never commit `.env` or any real API keys or database passwords to version control.

### 2. Run with Docker Compose (Recommended)

Start the analyzer's internal database, FastAPI backend, and Next.js frontend:

```bash
cd docker
docker compose up --build -d
```

Services will be available at:
- **Dashboard UI**: [http://localhost:3000](http://localhost:3000)
- **Analyzer Backend API**: [http://localhost:8000](http://localhost:8000)
- **API Swagger Documentation**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **Analyzer Internal DB**: `localhost:5432`

### 3. Local Development (Component by Component)

#### Backend (FastAPI)
```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

#### CLI Tool (Typer)
```bash
cd cli
pip install -e .
db-analyzer --help
```

#### Frontend Dashboard (Next.js)
```bash
cd frontend
npm install
npm run dev
```

---

## 🔒 Security Best Practices

1. **Target Database Safety**: `db-analyzer` only requires **read-only** credentials (`SELECT` and `EXPLAIN`) on target databases. It **never** executes modifying DDL/DML statements against user application databases.
2. **PII and Secret Scrubbing**: All SQL queries captured by the interceptor are normalized and parameterized before storage and before being sent to any LLM.
3. **Secret Hygiene**: Zero tolerance for plaintext secrets. Refer to [SECURITY.md](SECURITY.md) and [CONTRIBUTING.md](CONTRIBUTING.md) for enforcement rules.

---

## 📄 License

Distributed under the [MIT License](LICENSE).
