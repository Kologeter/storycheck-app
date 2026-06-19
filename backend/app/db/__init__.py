"""Database layer: declarative base, async engine/session, and ORM models.

Moved out of db_com.py in Phase 1, Slice 5. db_com.py re-exports these names so existing
call sites (and the migrate_db.py ops script) keep working unchanged.
"""
