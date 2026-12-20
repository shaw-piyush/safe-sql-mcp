"""Tests that need Postgres. They also pass on empty tables, which is what CI has."""

import contextlib
import logging
import os

import psycopg
import pytest

from server import db, safety
from server.tests.cases import ALLOWED, BLOCKED_OTHER, BLOCKED_WRITES
from server.tests.conftest import needs_db

pytestmark = needs_db


@pytest.fixture
def unprotected():
    """agent_ro with read-only mode off, so nothing but its grants can stop a write."""
    options = "-c default_transaction_read_only=off -c statement_timeout=500"
    url = os.environ["DATABASE_URL_READONLY"]
    with contextlib.closing(psycopg.connect(url, options=options)) as conn:
        assert conn.execute("SHOW transaction_read_only").fetchone() == ("off",)
        yield conn


def fingerprint():
    """Row counts, relations, grants and large objects: changes if anything was written."""
    with db.read_only() as conn:
        tables = [
            n
            for (n,) in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ]
        counts = {t: conn.execute(f'SELECT count(*) FROM "{t}"').fetchone() for t in tables}
        relations = conn.execute(
            "SELECT count(*), max(oid::bigint), string_agg(relacl::text, ' ' ORDER BY oid) "
            "FROM pg_class"
        ).fetchone()
        large_objects = conn.execute("SELECT count(*) FROM pg_largeobject_metadata").fetchone()
        return counts, relations, large_objects


@pytest.fixture(scope="module", autouse=True)
def nothing_changes():
    before = fingerprint()
    yield
    assert fingerprint() == before


@pytest.mark.parametrize("sql", BLOCKED_WRITES.values(), ids=BLOCKED_WRITES)
def test_grants_block_write(unprotected, sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        unprotected.execute(sql)


@pytest.mark.parametrize("sql", BLOCKED_OTHER.values(), ids=BLOCKED_OTHER)
def test_other_blocked_queries_write_nothing(unprotected, sql):
    # some of these succeed here, which is why the check exists; nothing_changes does the assert
    with contextlib.suppress(psycopg.Error):
        unprotected.execute(sql)


@pytest.mark.parametrize("sql", ALLOWED.values(), ids=ALLOWED)
def test_allowed_queries_run(sql):
    with db.read_only() as conn:
        columns, _, _ = db.fetch(conn, sql)
    assert columns


@pytest.mark.parametrize(
    "sql", ["SELECT 1; SELECT 2", "DELETE FROM orders", "SELECT 1 INTO x", "SET a.b = 1"]
)
def test_cursor_only_takes_one_select(sql):
    with db.read_only() as conn, pytest.raises(psycopg.Error):
        db.fetch(conn, sql)


def test_transaction_is_read_only():
    with db.read_only() as conn:
        assert conn.execute("SHOW transaction_read_only").fetchone() == ("on",)
        assert conn.execute("SHOW statement_timeout").fetchone() == ("5s",)


# every function the check accepts, out of the roughly 2,700 names in pg_proc
ALLOWED_FUNCTIONS = set(
    """
    abs age array_agg avg bool_and bool_or btrim ceil ceiling char_length character_length
    concat concat_ws corr count cume_dist date date_bin date_part date_trunc dense_rank exp
    extract first_value floor initcap interval justify_days justify_hours justify_interval
    lag last_value lead left length like ln log log10 lower ltrim make_date make_interval
    max min mod mode now nth_value ntile percent_rank percentile_cont percentile_disc
    position pow power rank regexp_like regexp_replace replace reverse right round
    row_number rtrim sign split_part sqrt starts_with stddev stddev_pop stddev_samp
    string_agg strpos substr substring sum to_char to_date to_timestamp trunc upper var_pop
    var_samp variance width_bucket
    """.split()
)


def test_no_other_postgres_function_is_allowed():
    logging.getLogger("sqlglot").setLevel(logging.CRITICAL)
    with db.read_only() as conn:
        functions = conn.execute("SELECT DISTINCT proname::text, pronargs FROM pg_proc").fetchall()
    accepted = set()
    for name, args in functions:
        # more than its own argument count, because that isn't always how sqlglot expects it
        for n in {args, 0, 1, 2, 3}:
            call = f"{name}({', '.join(['order_id'] * n)})"
            if safety.check(f"SELECT {call} FROM orders", {"orders"}).allowed:
                accepted.add(name)
    assert accepted == ALLOWED_FUNCTIONS


def test_row_functions_match_postgres():
    with db.read_only() as conn:
        names = conn.execute(
            """
            SELECT DISTINCT proname::text FROM pg_proc
            WHERE pronargs = 1 AND prokind = 'f' AND proargtypes[0]::regtype::text IN
              ('record', '"any"', 'anyelement', 'anynonarray', 'anycompatible',
               'anycompatiblenonarray')
            """
        ).fetchall()
    assert {name for (name,) in names} <= safety.ROW_FUNCTIONS
