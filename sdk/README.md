# db-analyzer-sdk

Python client library for capturing and sanitizing database queries from SQLAlchemy and asyncpg applications.

## Features
- **Zero App Latency**: Queries are buffered in an in-memory queue and dispatched asynchronously by a daemon worker thread.
- **Fail-Safe Reliability**: If the analyzer backend is offline or unreachable, errors are silently logged. The host application **never** crashes.
- **Automatic Parameter Sanitization**: Sensitive keys (passwords, tokens, secrets) and PII patterns (emails, credit cards) are redacted before transmission.
- **Traceback Extraction**: Accurately pinpoints the application code line and file that initiated the query, ignoring ORM internal frames.

## Quickstart

### 1. Install
```bash
pip install db-analyzer-sdk
```

### 2. Initialize in your application

```python
from db_analyzer_sdk import init_analyzer

# Call once at application startup (auto-discovers configuration in current directory)
init_analyzer()
```

SQLAlchemy engines are automatically intercepted by default.

### 3. asyncpg Usage
```python
import asyncpg
from db_analyzer_sdk import init_analyzer, instrument_asyncpg

init_analyzer()

pool = await asyncpg.create_pool(...)
pool = instrument_asyncpg(pool)

async with pool.acquire() as conn:
    await conn.fetch("SELECT * FROM users WHERE id = $1", user_id)
```
