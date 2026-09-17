# ==============================================================================
# Stage 1: Builder
# Compiles dependencies and builds wheels in an isolated temporary layer
# ==============================================================================
FROM python:3.12-slim AS builder

WORKDIR /build

# Install build dependencies for compiling binary extensions
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    python3-dev \
    && rm -rf /var/lib/apt/lists/*

# Create virtual environment
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Install pinned dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip setuptools wheel && \
    pip install --no-cache-dir -r requirements.txt


# ==============================================================================
# Stage 2: Final Runtime Image
# Minimal, secure production image running as non-root user
# ==============================================================================
FROM python:3.12-slim AS runner

# Security: Set Python runtime flags
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH" \
    PORT=8000

WORKDIR /app

# Install runtime PostgreSQL client library and curl for health checks
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create dedicated non-root user and group
RUN groupadd --system --gid 1001 appgroup && \
    useradd --system --uid 1001 --gid 1001 --no-create-home appuser

# Copy virtual environment from builder stage
COPY --from=builder /opt/venv /opt/venv

# Copy application source code with non-root ownership
COPY --chown=appuser:appgroup . /app

# Ensure /app and all subdirectories are owned by appuser with proper write permissions for tests and caches
RUN mkdir -p /app/.pytest_cache /app/.test-artifacts && \
    chown -R appuser:appgroup /app && \
    chmod -R u+rwx /app

# Switch to non-root execution
USER appuser

# Expose FastAPI listening port
EXPOSE 8000

# Container healthcheck targeting the /health endpoint
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Production server command
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
