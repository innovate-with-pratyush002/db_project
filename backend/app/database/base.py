"""SQLAlchemy Base and Encrypted Column Type Decorator."""

from typing import Any
from sqlalchemy import Text, TypeDecorator
from sqlalchemy.orm import DeclarativeBase

from app.core.security import decrypt_json, decrypt_string, encrypt_json, encrypt_string


class Base(DeclarativeBase):
    """Base declarative class for all analyzer SQLAlchemy models."""
    pass


class EncryptedJSON(TypeDecorator):
    """SQLAlchemy TypeDecorator that encrypts JSON/Dict data before persisting

    to the database using Fernet symmetric encryption and decrypts it on read.
    Column type in database is TEXT.
    """
    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect) -> str | None:
        if value is None:
            return None
        return encrypt_json(value)

    def process_result_value(self, value: str | None, dialect) -> Any:
        if value is None:
            return None
        return decrypt_json(value)


class EncryptedString(TypeDecorator):
    """SQLAlchemy TypeDecorator that encrypts plaintext string data before persisting

    to the database using Fernet symmetric encryption and decrypts it on read.
    Column type in database is TEXT.
    """
    impl = Text
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect) -> str | None:
        if value is None:
            return None
        return encrypt_string(value)

    def process_result_value(self, value: str | None, dialect) -> str | None:
        if value is None:
            return None
        return decrypt_string(value)
