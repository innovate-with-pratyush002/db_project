# Backend Service (`backend/`)

FastAPI analyzer service responsible for:
- Database query interception and normalization
- Deterministic performance and risk detection (N+1, missing index, expensive joins, transaction/lock risks)
- LLM-assisted remediation explanation generation
- Analysis run management and findings persistence
- REST API serving both the CLI tool and the Next.js frontend dashboard

*Implementation will be added in Phase 1.*
