# Security Policy

The `db-analyzer` project team takes security, database integrity, and credential privacy seriously. Because this software interacts directly with application databases and processes SQL queries, strict security guarantees must be preserved at every layer.

---

## 🛡️ Reporting a Vulnerability

If you discover a security vulnerability or potential exploit in `db-analyzer`, **DO NOT open a public GitHub issue**. Publicly disclosing an unpatched flaw puts users at risk.

Please report the issue responsibly by:
1. **GitHub Security Advisory**: Navigate to the repository's **Security** tab and click **"Report a vulnerability"**.
2. **Direct Email Disclosure**: If GitHub Advisories are unavailable, email `security@db-analyzer.local` (or the repository maintainers) with:
   - A detailed description of the vulnerability.
   - Exact steps or proof-of-concept (PoC) to reproduce the issue.
   - Affected components (`backend`, `cli`, `frontend`, or `docker`).
   - Potential impact on target databases or confidentiality.

### Response Timeline
- **Acknowledgment**: Within 48 hours of receipt.
- **Triage & Assessment**: Within 5 business days.
- **Patch & Advisory Release**: Coordinated with the reporter before public disclosure.

---

## 🔐 Core Security Principles for Database Analysis

### 1. Read-Only Target Database Access
- `db-analyzer` should **always** connect to target databases using a dedicated **read-only user account**.
- Recommended PostgreSQL permission grant:
  ```sql
  CREATE USER db_analyzer_ro WITH PASSWORD '<strong_password>';
  GRANT CONNECT ON DATABASE app_db TO db_analyzer_ro;
  GRANT USAGE ON SCHEMA public TO db_analyzer_ro;
  GRANT SELECT ON ALL TABLES IN SCHEMA public TO db_analyzer_ro;
  ```
- `db-analyzer` never executes `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, or `TRUNCATE` queries on target databases.

### 2. Safe Query Plan Execution
- When capturing query plans, prefer `EXPLAIN` without `ANALYZE` for unknown or potentially heavy queries to avoid unintended execution side effects or CPU contention.
- Parameterized values (literals) must be replaced with placeholder variables (`$1`, `?`) during normalization before storage and LLM consumption.

### 3. PII & Query Sanitization
- `db-analyzer` includes an automated sanitization step that scrubs sensitive fields (passwords, tokens, credit card numbers, personal identifiers) from queries prior to sending prompts to any LLM engine.

### 4. Zero Secrets in Source Control
- No passwords, tokens, private keys, or API credentials may ever be committed to git.
- Secrets must be loaded exclusively via environment variables (`.env` ignored by `.gitignore`) or external secret managers.

---

## 📦 Supported Versions

| Version | Supported | Notes |
| :--- | :--- | :--- |
| `0.1.x` (Development) | :white_check_mark: | Active development version |
| `< 0.1.0` | :x: | Legacy / prototype |

---

## 📜 Vulnerability Handling Process

1. **Confirmation**: Maintainers replicate and evaluate the impact in an isolated test environment.
2. **Fix Development**: A fix is developed in a private security fork.
3. **Review & Backport**: The security patch is reviewed and backported if applicable.
4. **Release & Advisory**: A new release is tagged and a CVE / GitHub Security Advisory is published with credit to the reporter.
