"""Run queries as agent_ro, always read-only and always rolled back."""

import json
import math
import os
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from typing import Any

import psycopg

STATEMENT_TIMEOUT = "5s"
MAX_ROWS = 200
MAX_CELL = 500


@contextmanager
def read_only() -> Iterator[psycopg.Connection]:
    """Open a fresh connection, so no session state carries over between calls."""
    conn = psycopg.connect(os.environ["DATABASE_URL_READONLY"], connect_timeout=5)
    try:
        conn.read_only = True  # transactions start with BEGIN READ ONLY
        conn.execute(f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT}'")
        yield conn
    finally:
        conn.close()  # nothing ever commits, so closing rolls back


def fetch(conn: psycopg.Connection, sql: str) -> tuple[list[str], list[list[Any]], bool]:
    """Return column names, up to MAX_ROWS rows, and whether there were more."""
    # a server-side cursor leaves the query text alone, unlike wrapping it in SELECT ... LIMIT
    # it also only takes one statement, and only a plain SELECT
    with conn.cursor(name="query") as cur:
        cur.execute(sql)
        columns = [column.name for column in cur.description or []]
        rows = cur.fetchmany(MAX_ROWS + 1)
    return columns, [[cell(v) for v in row] for row in rows[:MAX_ROWS]], len(rows) > MAX_ROWS


def cell(value: Any) -> Any:
    """Make a value JSON-friendly and cap its length."""
    if value is None or isinstance(value, bool | int):
        return value
    if isinstance(value, Decimal | float):
        return float(value) if math.isfinite(value) else str(value)
    if isinstance(value, list):
        value = json.dumps([cell(v) for v in value], ensure_ascii=False)
    text = str(value)
    return text if len(text) <= MAX_CELL else text[:MAX_CELL] + "... (truncated)"
