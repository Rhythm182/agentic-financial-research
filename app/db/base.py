"""
Declarative base for all SQLAlchemy models.

Every model class (in models.py) inherits from `Base`. SQLAlchemy uses
`Base.metadata` to know the full set of tables that exist — Alembic reads
that same metadata to autogenerate migrations by diffing it against
whatever's actually in the database.
"""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
