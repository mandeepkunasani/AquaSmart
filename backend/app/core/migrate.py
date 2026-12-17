"""Lightweight, idempotent schema upgrade for existing databases.

`Base.metadata.create_all` creates missing TABLES but never adds COLUMNS to tables that already exist. This module adds
missing columns (nullable or with a simple default) so a v1.0 database upgrades in place without losing data.
It does not drop, rename or retype anything. For production PostgreSQL, Alembic is still recommended (docs/DEPLOYMENT.md).
"""
import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.types import JSON, Boolean, Float, Integer

log = logging.getLogger("aquasmart.migrate")


def _default_sql(col) -> str:
    d = col.default.arg if col.default is not None and getattr(col.default, "is_scalar", False) else None
    if isinstance(col.type, JSON):
        return "'[]'" if isinstance(d, list) or col.name.endswith("log") else "'{}'"
    if d is None:
        return "NULL"
    if isinstance(d, bool):
        return "1" if d else "0"
    if isinstance(d, (int, float)):
        return str(d)
    return "'" + str(d).replace("'", "''") + "'"


def ensure_columns(engine: Engine, metadata) -> list[str]:
    added: list[str] = []
    insp = inspect(engine)
    existing_tables = set(insp.get_table_names())
    with engine.begin() as conn:
        for table in metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                if not col.nullable and col.default is None and col.server_default is None:
                    log.error("cannot auto-add NOT NULL column %s.%s without default", table.name, col.name)
                    continue
                ddl = col.type.compile(dialect=engine.dialect)
                default = _default_sql(col)
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {ddl} DEFAULT {default}'))
                added.append(f"{table.name}.{col.name}")
                log.info("added column %s.%s", table.name, col.name)
    return added
