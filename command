# ==============================================================================
# db-analyzer: Local Run & External Project SDK Testing Commands
# ==============================================================================

# ------------------------------------------------------------------------------
# 1. Start db-analyzer Stack Locally
# ------------------------------------------------------------------------------

# Option A: Recommended if your test app's PostgreSQL runs on localhost (host machine)
# Terminal 1: Start internal analyzer DB in Docker
cd /home/pratyush/Development/GitHub/FinalYear/project
docker compose -f docker/docker-compose.yml up -d analyzer-db

# Terminal 1 (continued) or Terminal 2: Run FastAPI backend locally
cd /home/pratyush/Development/GitHub/FinalYear/project/backend
source .venv/bin/activate
export DATABASE_URL="postgresql+asyncpg://analyzer_user:analyzer_dev_password@localhost:5432/analyzer_db"
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 3: Run Next.js frontend dashboard locally
cd /home/pratyush/Development/GitHub/FinalYear/project/frontend
npm run dev

# --- OR ---

# Option B: Full Docker Compose stack (note: target DB inside config.yaml shouldn't be container-local "localhost" unless DB is in Docker/gateway IP)
cd /home/pratyush/Development/GitHub/FinalYear/project
docker compose -f docker/docker-compose.yml up --build -d
docker compose -f docker/docker-compose.yml ps

# Verify backend health
curl http://localhost:8000/health


# ------------------------------------------------------------------------------
# 2. Install CLI & SDK in Another (Test) Project
# ------------------------------------------------------------------------------
cd /path/to/your-test-project
python3 -m venv .venv
source .venv/bin/activate

pip install -e /home/pratyush/Development/GitHub/FinalYear/project/cli
pip install -e "/home/pratyush/Development/GitHub/FinalYear/project/sdk[all]"

# Verify CLI installation
db-analyzer --help


# ------------------------------------------------------------------------------
# 3. Point CLI & SDK to Local Backend (Required in test project terminal)
# ------------------------------------------------------------------------------
export DB_ANALYZER_API_URL="http://localhost:8000/api/v1"


# ------------------------------------------------------------------------------
# 4. Initialize Project & Configure Target Database
# ------------------------------------------------------------------------------
cd /path/to/your-test-project
db-analyzer init

# Now edit .db-analyzer/config.yaml and replace placeholders:
# target_database:
#   host: "localhost"
#   port: 5433
#   database: "test_app_db"
#   username: "postgres"
#   password: "your_password"


# ------------------------------------------------------------------------------
# 5. Test SDK Integration in Your Test App (e.g. test_app.py)
# ------------------------------------------------------------------------------
cat << 'EOF' > test_app.py
from sqlalchemy import create_engine, text
from db_analyzer_sdk import init_analyzer, flush_analyzer, shutdown_analyzer

# Auto-reads .db-analyzer/.credentials and DB_ANALYZER_API_URL
init_analyzer()

engine = create_engine("postgresql+psycopg2://postgres:your_password@localhost:5433/test_app_db")
with engine.connect() as conn:
    users = conn.execute(text("SELECT id FROM users LIMIT 20")).fetchall()
    for (uid,) in users:
        conn.execute(text("SELECT * FROM orders WHERE user_id = :uid"), {"uid": uid}).fetchall()

flush_analyzer()
shutdown_analyzer()
EOF

# Run your test app (with DB_ANALYZER_API_URL exported in the same shell)
python test_app.py


# ------------------------------------------------------------------------------
# 6. Trigger Analysis & View Report
# ------------------------------------------------------------------------------
db-analyzer start
# (For subsequent runs you can also use: db-analyzer analyze)

# Open the magic-link URL printed in terminal (e.g. http://localhost:3000/report/<run_id>?token=...)
# Or open full dashboard at: http://localhost:3000/login (admin@example.com / adminpassword)
