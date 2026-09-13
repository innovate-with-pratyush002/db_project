"""Database Package Initialization.

Exports Base, async session helpers, and all ORM models.
"""

from app.database.base import Base, EncryptedJSON, EncryptedString
from app.database.models import (
    AIExplanation,
    AnalysisRun,
    AnalysisStatus,
    Finding,
    FindingSeverity,
    FindingType,
    Project,
    Query,
    QueryExecution,
    Recommendation,
    User,
)
from app.database.session import (
    async_engine,
    async_session_factory,
    create_tables,
    drop_tables,
    get_db,
)

__all__ = [
    "Base",
    "EncryptedJSON",
    "EncryptedString",
    "User",
    "Project",
    "AnalysisRun",
    "Query",
    "QueryExecution",
    "Finding",
    "Recommendation",
    "AIExplanation",
    "AnalysisStatus",
    "FindingType",
    "FindingSeverity",
    "async_engine",
    "async_session_factory",
    "get_db",
    "create_tables",
    "drop_tables",
]
