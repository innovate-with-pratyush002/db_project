# ==============================================================================
# Placeholder Dockerfile for backend (FastAPI analyzer service)
# Note: Full multi-stage build, poetry/pip dependencies, and uvicorn entrypoint
# will be populated in Phase 1 (Step 3).
# ==============================================================================
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Placeholder instruction to ensure valid image build
COPY . /app

EXPOSE 8000

# Keep-alive placeholder command for skeleton validation
CMD ["python", "-c", "import time; print('FastAPI Analyzer API skeleton ready.'); time.sleep(infinity if hasattr(time, 'infinity') else 315360000)"]
