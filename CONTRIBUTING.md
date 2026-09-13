# Contributing to db-analyzer

Thank you for your interest in contributing to **db-analyzer**! This document outlines our development guidelines, code standards, and security requirements.

---

## 🚨 Cardinal Rule: NEVER COMMIT SECRETS

Security is a primary concern for `db-analyzer`. Because this application handles database connection strings, API keys, and SQL query plans, strict credential hygiene is required:

1. **Zero Secret Policy**:
   - **Never** commit `.env` files, production credentials, database passwords, JWT private keys, or LLM API keys (`OPENAI_API_KEY`, `GEMINI_API_KEY`, etc.).
   - All sample configurations must go into `.env.example` using dummy placeholder values (e.g., `replace_with_your_api_key`).
2. **Never Commit Query Dumps Containing Sensitive PII**:
   - Test queries, fixtures, and mocks must use synthetic data.
   - Any query examples included in tests or documentation must have parameters stripped or anonymized.
3. **Automated Secret Detection**:
   - We recommend installing and running `pre-commit` with secret scanning tools such as `gitleaks` or `detect-secrets`:
     ```bash
     pip install pre-commit
     pre-commit install
     ```
4. **Accidental Exposure Protocol**:
   - If you accidentally commit a secret, **consider it immediately compromised**.
   - Rotate the secret immediately in your cloud provider/database.
   - Do NOT just delete the file in a new commit — notify the maintainers to purge git history.

---

## 🛠️ Monorepo Structure

```
db-analyzer/
├── backend/          # FastAPI service (Python 3.11+)
├── cli/              # Typer CLI application (Python 3.11+)
├── frontend/          # Next.js 14 App Router + Tailwind (TypeScript)
├── docker/            # Docker Compose & Dockerfiles
├── docs/              # System specifications & detector guides
└── .github/           # CI/CD Workflows
```

---

## 🔄 Development Workflow

1. **Fork and Clone**:
   ```bash
   git clone https://github.com/<your-username>/db-analyzer.git
   cd db-analyzer
   ```

2. **Branch Naming**:
   Use structured branch names following the format `<type>/<short-description>`:
   - `feat/n-plus-one-detector`
   - `fix/query-normalization-regex`
   - `docs/explain-analyze-guide`
   - `chore/upgrade-fastapi`

3. **Code Formatting & Linting**:
   - **Python (backend & cli)**:
     - Formatter: `ruff format` or `black`
     - Linter: `ruff check`
     - Type checking: `mypy`
   - **Frontend (TypeScript)**:
     - Formatter: `prettier`
     - Linter: `eslint`

4. **Testing**:
   - Ensure all existing unit and integration tests pass before submitting a pull request:
     ```bash
     # Backend tests
     cd backend && pytest
     
     # CLI tests
     cd cli && pytest
     
     # Frontend tests
     cd frontend && npm test
     ```

5. **Commit Message Guidelines**:
   Follow [Conventional Commits](https://www.conventionalcommits.org/):
   - `feat: add sequential scan threshold detector`
   - `fix: resolve race condition in async query interceptor`
   - `docs: update local setup guide in README`
   - `test: add unit test for N+1 query loop grouping`

---

## 📋 Pull Request Checklist

Before opening a PR, please verify:
- [ ] No secrets, keys, or real credentials are included in any diff.
- [ ] No personal or proprietary database connection strings are present.
- [ ] New features include corresponding unit tests.
- [ ] Linting and type checks pass cleanly.
- [ ] Documentation has been updated for any new detectors, CLI flags, or API endpoints.
- [ ] Commit history is concise and descriptive.

---

## 💬 Community & Questions

If you encounter issues or have architectural proposals, please open an issue in the GitHub repository or discuss it in the project discussions tab.
