"""SQLAlchemy declarative base (moved from db_com.py, Phase 1, Slice 5).

The metadata schema is hardcoded to "public": the legacy SCHEMA env var was read into a local
but never applied, so keeping it hardcoded preserves behaviour (see docs/REFACTOR-PLAN.md §4).
"""

from sqlalchemy import MetaData
from sqlalchemy.orm import declarative_base

Base = declarative_base(metadata=MetaData(schema="public"))
