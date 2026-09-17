# Production Deployment Guide: db-analyzer

This document details the production architecture, deployment workflows, mandatory environment configurations, security hardening procedures, and credential encryption key rotation protocols for **`db-analyzer`**.

---

## 1. System Architecture

```text
                               Internet / VPN
                                     │
                                     ▼
                    +─────────────────────────────────+
                    |  Reverse Proxy / Load Balancer   |
                    |      (Nginx / Traefik / ALB)    |
                    |     Enforces HTTPS & TLS 1.3    |
                    +─────────────────────────────────+
                                     │
                 ┌───────────────────┴───────────────────┐
                 │ Host: app.domain.com                  │ Host: api.domain.com
                 ▼                                       ▼
    +─────────────────────────+             +─────────────────────────+
    |   dashboard (Port 3000) |             |  analyzer-api (Port 8000)|
    |   Next.js 14 Standalone |             |     FastAPI ASGI Engine |
    |   Non-root user: nextjs |             |   Non-root user: appuser|
    +─────────────────────────+             +─────────────────────────+
                 │                                       │
                 │                                       ▼
                 │                          +─────────────────────────+
                 │                          |  analyzer-db (Postgres) |
                 │                          |   Runs, Queries, Risks  |
                 └──────────────────────────┼─────────────────────────+
                                            │
                                            ▼ (Read-Only EXPLAIN Plans)
                               +─────────────────────────+
                               |     Target Database     |
                               |  Production PostgreSQL  |
                               +─────────────────────────+
```

---

## 2. Production Prerequisites

1. **Docker Engine 24.0+** & **Docker Compose v2.20+** (or Kubernetes 1.28+).
2. **PostgreSQL 16** instance for internal analyzer metadata storage.
3. **Valid SSL/TLS Certificate** terminating at your reverse proxy or ingress.
4. **Dedicated Read-Only PostgreSQL Role** on each target application database.

---

## 3. Required Environment Variables Reference

Create a secure `.env` file in the project root. Never commit this file to version control.

| Variable | Required | Description & Security Constraint | Example Value |
| :--- | :--- | :--- | :--- |
| `ENVIRONMENT` | **Yes** | Must be set to `production` or `staging`. | `production` |
| `DEBUG` | **Yes** | Set to `false`. Disables interactive tracebacks. | `false` |
| `LOG_LEVEL` | No | Structured logging level. Default: `INFO`. | `INFO` |
| `JWT_SECRET_KEY` | **Yes** | Minimum 32-character high-entropy secret. | `openssl rand -hex 32` |
| `JWT_ALGORITHM` | No | Cryptographic algorithm for JWT. | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | No | Access token lifespan in minutes. | `15` |
| `DB_ENCRYPTION_KEY` | **Yes** | 32-byte url-safe base64 Fernet encryption key. | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `ANALYZER_DB_USER` | **Yes** | Username for analyzer internal DB. | `analyzer_prod_user` |
| `ANALYZER_DB_PASSWORD` | **Yes** | High-entropy password for internal DB. | `openssl rand -base64 24` |
| `ANALYZER_DB_NAME` | **Yes** | Database name for analyzer metadata. | `analyzer_prod_db` |
| `ANALYZER_DB_HOST` | **Yes** | Hostname of internal PostgreSQL service. | `analyzer-db` |
| `ANALYZER_DATABASE_URL` | **Yes** | Full asyncpg connection string. | `postgresql+asyncpg://user:pass@host:5432/db` |
| `ALLOWED_ORIGINS` | **Yes** | Comma-separated list of exact dashboard domains. Wildcard `*` is strictly forbidden. | `https://dashboard.analyzer.internal` |
| `REPORT_LINK_SECRET` | **Yes** | Dedicated cryptographic secret for signing public magic-link report tokens. | `openssl rand -hex 32` |
| `DASHBOARD_BASE_URL` | No | Base URL of dashboard for public report links. Default: `http://localhost:3000`. | `https://dashboard.analyzer.internal` |
| `LLM_PROVIDER` | No | AI explanation backend (`gemini`, `openai`, `local`). | `gemini` |
| `LLM_API_KEY` | **Yes** | API key for the chosen LLM provider. | `AIzaSy...` |
| `LLM_MODEL` | No | Model identifier. | `gemini-1.5-flash` |
| `NEXT_PUBLIC_API_URL` | **Yes** | Public or internal URL where dashboard accesses backend. | `https://api.analyzer.internal/api/v1` |

---

## 4. Target Database Credential Encryption & Key Rotation

Target PostgreSQL connection parameters (host, port, database, user, password) are encrypted at rest in `projects.postgres_connection_config` using **AES-128-CBC Fernet symmetric encryption**.

### Encryption Key Generation
```bash
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### Encryption Key Rotation Procedure

When rotating `DB_ENCRYPTION_KEY` in production:

1. **Generate the New Fernet Key:**
   ```bash
   NEW_KEY=$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
   echo "New Key: $NEW_KEY"
   ```

2. **Run the Database Re-encryption Script:**
   Execute this migration script inside the running `analyzer-api` container or management pod:
   ```python
   import os, asyncio
   from cryptography.fernet import Fernet
   from sqlalchemy import select
   from app.database.session import async_session_factory
   from app.database.models import Project
   from app.core.security import decrypt_json, encrypt_json

   OLD_KEY = os.environ["DB_ENCRYPTION_KEY"]
   NEW_KEY = os.environ["NEW_DB_ENCRYPTION_KEY"]

   async def rotate_keys():
       async with async_session_factory() as db:
           stmt = select(Project).where(Project.postgres_connection_config.isnot(None))
           projects = (await db.execute(stmt)).scalars().all()
           print(f"Re-encrypting {len(projects)} project credentials...")
           for proj in projects:
               # Read raw ciphertext directly
               raw_cipher = proj.__dict__["postgres_connection_config"]
               if raw_cipher:
                   decrypted_data = decrypt_json(raw_cipher, key=OLD_KEY)
                   new_cipher = encrypt_json(decrypted_data, key=NEW_KEY)
                   proj.postgres_connection_config = new_cipher
           await db.commit()
           print("Key rotation complete.")

   asyncio.run(rotate_keys())
   ```

3. **Update `.env`:**
   Replace `DB_ENCRYPTION_KEY` with the `NEW_KEY` value.

4. **Restart Services:**
   ```bash
   docker compose restart analyzer-api
   ```

---

## 5. Security & Hardening Checklist

- [x] **Zero Plaintext Credentials in Logs**: Verified via logging audit. User emails are masked (`u***@domain.com`), and target database passwords/API keys are never printed.
- [x] **Strict Input Parameterization**: All SQL queries across the application utilize SQLAlchemy ORM `select()` or parameterized `$1` bind variables via `asyncpg`. No string concatenation is used for dynamic queries.
- [x] **Rate Limiting Active**:
  - `/api/v1/auth/login`: 5 requests per minute per IP.
  - `/api/v1/auth/register`: 10 requests per hour per IP.
  - `/api/v1/projects/{id}/analyze`: 10 triggers per minute per IP.
  - `/api/v1/projects/{id}/regenerate-key`: 5 requests per minute per IP.
- [x] **Production HTTPS & HSTS**: All HTTP requests are redirected to HTTPS with `301 Moved Permanently`. The `Strict-Transport-Security: max-age=31536000; includeSubDomains; preload` header is automatically appended.
- [x] **Minimal Non-Root Containers**:
  - `analyzer-api`: Runs as `appuser` (UID 1001).
  - `dashboard`: Runs as `nextjs` (UID 1001).
- [x] **Least-Privilege Database Role**: On the target application database, provision a read-only role with `SELECT` permissions and explicit transaction timeouts:
  ```sql
  CREATE ROLE db_analyzer_readonly WITH LOGIN PASSWORD 'strong_password';
  GRANT CONNECT ON DATABASE app_prod TO db_analyzer_readonly;
  GRANT USAGE ON SCHEMA public TO db_analyzer_readonly;
  GRANT SELECT ON ALL TABLES IN SCHEMA public TO db_analyzer_readonly;
  ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO db_analyzer_readonly;
  ALTER ROLE db_analyzer_readonly SET statement_timeout = '15s';
  ALTER ROLE db_analyzer_readonly SET default_transaction_read_only = on;
  ```
- [x] **Secrets Scanning**: Ensure `gitleaks` is executed prior to every production release:
  ```bash
  gitleaks detect --source . -v
  ```

---

## 6. Production Deployment via Docker Compose

### Step 1: Clone Repository & Prepare Environment
```bash
git clone https://github.com/your-org/db-analyzer.git
cd db-analyzer

cp .env.example .env
# Secure file permissions (owner readable only)
chmod 600 .env

# Populate production secrets in .env
nano .env
```

### Step 2: Launch Stack
```bash
cd docker
docker compose up --build -d
```

### Step 3: Verify Health Checks
```bash
docker compose ps
```
Ensure all 3 containers report `healthy`:
```text
NAME                     IMAGE                 STATUS
db-analyzer-db           postgres:16-alpine    Up (healthy)
db-analyzer-api          docker-analyzer-api   Up (healthy)
db-analyzer-dashboard    docker-dashboard      Up (healthy)
```

### Step 4: Run Initial Migrations (If Not Auto-Applied)
```bash
docker compose exec analyzer-api alembic upgrade head
```

### Step 5: Run Verification & Integration Tests
Verify the running deployment using the isolated test runners:
```bash
# 1. Backend test suite inside the analyzer-api container (158 tests, zero CLI/Typer dependencies)
docker compose exec analyzer-api pytest tests/

# 2. Cross-layer End-to-End integration test (CLI + API + Database + Report security)
docker compose --env-file .env -f docker/docker-compose.yml -f docker/docker-compose.test.yml run --rm test-e2e
```

---

## 7. Backup and Disaster Recovery

### Backing Up the Analyzer Database
```bash
docker compose exec analyzer-db pg_dump -U analyzer_user analyzer_db | gzip > backup_$(date +%Y%m%d_%H%M%S).sql.gz
```

### Restoring the Analyzer Database
```bash
gunzip -c backup_YYYYMMDD_HHMMSS.sql.gz | docker compose exec -T analyzer-db psql -U analyzer_user -d analyzer_db
```
