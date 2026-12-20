"""What the three tools do. The MCP wiring is in main.py."""

import json
import logging
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg import sql as pgsql
from pydantic import BaseModel

from server import db, safety

SAMPLE_ROWS = 3

# one JSON line per tool call, on stderr because stdout carries the protocol in stdio mode
audit_log = logging.getLogger("audit")
audit_log.setLevel(logging.INFO)
audit_log.propagate = False
audit_log.addHandler(logging.StreamHandler(sys.stderr))


class ToolFailure(Exception):
    """An expected failure, with a message the caller can act on."""

    def __init__(self, error: str, message: str) -> None:
        super().__init__(message)
        self.error = error


class Table(BaseModel):
    name: str
    row_count: int
    comment: str | None


class TableList(BaseModel):
    tables: list[Table]


class Column(BaseModel):
    name: str
    type: str
    nullable: bool
    comment: str | None


class TableDescription(BaseModel):
    name: str
    comment: str | None
    columns: list[Column]
    keys: list[str]
    sample_rows: list[dict[str, Any]]


class QueryResult(BaseModel):
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    truncated: bool


def list_tables() -> TableList:
    with _audited("list_tables", {}) as record, _connection() as conn:
        tables = [
            Table(name=name, row_count=_count(conn, name), comment=comment)
            for name, comment in _tables(conn).items()
        ]
        record["row_count"] = len(tables)
        return TableList(tables=tables)


def describe_table(table: str) -> TableDescription:
    with _audited("describe_table", {"table": table}) as record, _connection() as conn:
        tables = _tables(conn)
        if table not in tables:
            raise ToolFailure(
                "unknown_table", f"no table named {table!r}; the tables are: {', '.join(tables)}"
            )
        columns = conn.execute(
            """
            SELECT attname, format_type(atttypid, atttypmod), NOT attnotnull,
                   col_description(attrelid, attnum)
            FROM pg_attribute
            WHERE attrelid = format('public.%%I', %s::text)::regclass
              AND attnum > 0 AND NOT attisdropped
            ORDER BY attnum
            """,
            [table],
        ).fetchall()
        keys = conn.execute(
            """
            SELECT pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conrelid = format('public.%%I', %s::text)::regclass AND contype IN ('p', 'f')
            ORDER BY contype DESC, conname
            """,
            [table],
        ).fetchall()
        # table is one of the names above by now, and Identifier quotes it anyway
        sample = conn.execute(
            pgsql.SQL("SELECT * FROM public.{} LIMIT {}").format(
                pgsql.Identifier(table), SAMPLE_ROWS
            )
        ).fetchall()
        record["row_count"] = len(sample)
        names = [name for name, *_ in columns]
        return TableDescription(
            name=table,
            comment=tables[table],
            columns=[Column(name=n, type=t, nullable=null, comment=c) for n, t, null, c in columns],
            keys=[key for (key,) in keys],
            sample_rows=[dict(zip(names, map(db.cell, values), strict=True)) for values in sample],
        )


def run_query(sql: str) -> QueryResult:
    with _audited("run_query", {"sql": sql}) as record, _connection() as conn:
        verdict = safety.check(sql, _tables(conn))
        if not verdict.allowed:
            raise ToolFailure("rejected", verdict.reason)
        columns, rows, truncated = db.fetch(conn, sql)
        record["row_count"] = len(rows)
        return QueryResult(columns=columns, rows=rows, row_count=len(rows), truncated=truncated)


def _tables(conn: psycopg.Connection) -> dict[str, str | None]:
    """Public tables and their comments, read every time so a reload can't leave this stale."""
    return dict(
        conn.execute(
            """
            SELECT relname, obj_description(oid, 'pg_class')
            FROM pg_class
            WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p', 'v', 'm')
            ORDER BY relname
            """
        ).fetchall()
    )


def _count(conn: psycopg.Connection, table: str) -> int:
    query = pgsql.SQL("SELECT count(*) FROM public.{}").format(pgsql.Identifier(table))
    return conn.execute(query).fetchone()[0]


@contextmanager
def _connection() -> Iterator[psycopg.Connection]:
    """Turn database errors into messages that are safe and useful to send back."""
    try:
        with db.read_only() as conn:
            yield conn
    except psycopg.errors.QueryCanceled:
        raise ToolFailure(
            "timeout", f"the query ran longer than {db.STATEMENT_TIMEOUT} and was stopped"
        ) from None
    except psycopg.Error as e:
        if not e.diag.message_primary:
            # connection problems; the details have the host and user in them
            raise ToolFailure("unavailable", "the database is not reachable") from e
        message = e.diag.message_primary
        if e.diag.message_hint:
            message += f" ({e.diag.message_hint})"
        raise ToolFailure("sql_error", message) from None


@contextmanager
def _audited(tool: str, arguments: dict[str, Any]) -> Iterator[dict[str, Any]]:
    record = {
        "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "tool": tool,
        "input": arguments,
        "verdict": "allowed",
        "reason": "ok",
        "row_count": None,
    }
    start = time.perf_counter()
    try:
        yield record
    except ToolFailure as e:
        record["verdict"] = "rejected" if e.error in ("rejected", "unknown_table") else "error"
        record["reason"] = f"{e.error}: {e}"
        raise
    except Exception as e:
        record["verdict"] = "error"
        record["reason"] = type(e).__name__
        raise
    finally:
        record["duration_ms"] = round((time.perf_counter() - start) * 1000, 1)
        audit_log.info(json.dumps(record))
