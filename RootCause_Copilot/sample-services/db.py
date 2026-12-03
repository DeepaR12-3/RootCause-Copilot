"""Database helper shared by inventory and payment."""
import logging
import os

import psycopg
from fastapi import HTTPException
from shop_common import DB_ERRORS


def run_query(service: str, logger: logging.Logger, sql: str, params: tuple = (), fetch: bool = True) -> list:
    """Run one statement on a short-lived connection, using little memory while idle."""
    try:
        with psycopg.connect(os.environ["SHOP_DB_URL"], connect_timeout=1) as conn:
            cursor = conn.execute(sql, params)
            return cursor.fetchall() if fetch else []
    except psycopg.OperationalError as exc:
        DB_ERRORS.labels(service).inc()
        first_line = str(exc).strip().splitlines()[0] if str(exc).strip() else "unknown"
        logger.error("database connection failed: %s", first_line)
        raise HTTPException(503, "database unavailable") from exc


def ensure_schema(logger: logging.Logger) -> None:
    """Create tables and seed data. A database outage at startup is logged, not fatal."""
    statements = (
        "CREATE TABLE IF NOT EXISTS products (id INT PRIMARY KEY, name TEXT NOT NULL, stock INT NOT NULL)",
        "CREATE TABLE IF NOT EXISTS payments (id SERIAL PRIMARY KEY, product_id INT NOT NULL, amount INT NOT NULL,"
        " created_at TIMESTAMPTZ DEFAULT now())",
        "INSERT INTO products VALUES (1,'Keyboard',1000000),(2,'Mouse',1000000),(3,'Monitor',1000000)"
        " ON CONFLICT DO NOTHING",
    )
    try:
        with psycopg.connect(os.environ["SHOP_DB_URL"], connect_timeout=2) as conn:
            # inventory and payment start together; only one may create the tables at a time.
            conn.execute("SELECT pg_advisory_xact_lock(4242)")
            for statement in statements:
                conn.execute(statement)
    except psycopg.OperationalError as exc:
        logger.warning("schema setup skipped, database unavailable: %s", str(exc).strip().splitlines()[0])
