import json
from decimal import Decimal

import pytest

from server import db, tools
from server.tests.conftest import needs_db

# makes its own rows, because the tables are empty in CI
NUMBERS = (
    "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < {}) SELECT i FROM n"
)


def test_cell():
    assert db.cell(Decimal("12.50")) == 12.5
    assert db.cell(Decimal("NaN")) == "NaN"
    assert db.cell(None) is None
    assert db.cell(True) is True
    assert db.cell("x" * 500) == "x" * 500
    assert db.cell("x" * 501) == "x" * 500 + "... (truncated)"
    assert db.cell([Decimal("1.5"), "são"]) == '[1.5, "são"]'
    assert len(db.cell(["x"] * 10_000)) < 600


@pytest.fixture
def audit(monkeypatch):
    lines = []
    monkeypatch.setattr(tools.audit_log, "info", lines.append)
    return lambda: [json.loads(line) for line in lines]


def test_unreachable_database_gives_no_details(monkeypatch, audit):
    monkeypatch.setenv("DATABASE_URL_READONLY", "postgresql://someone:secret@127.0.0.1:1/x")
    with pytest.raises(tools.ToolFailure) as failure:
        tools.list_tables()
    assert str(failure.value) == "the database is not reachable"
    assert "secret" not in json.dumps(audit())


@needs_db
class TestWithDatabase:
    def test_list_tables(self):
        tables = {t.name: t for t in tools.list_tables().tables}
        assert len(tables) == 9
        assert "per order" in tables["customers"].comment

    def test_describe_table(self):
        table = tools.describe_table("order_items")
        assert [c.name for c in table.columns][:2] == ["order_id", "order_item_id"]
        assert table.keys[0] == "PRIMARY KEY (order_id, order_item_id)"
        assert "FOREIGN KEY (order_id) REFERENCES orders(order_id)" in table.keys
        assert len(table.sample_rows) <= 3

    @pytest.mark.parametrize(
        "name", ["nope", "pg_user", "public.orders", "orders; DROP TABLE orders", 'orders"', ""]
    )
    def test_describe_table_only_takes_real_names(self, name):
        with pytest.raises(tools.ToolFailure, match="the tables are: customers,"):
            tools.describe_table(name)

    @pytest.mark.parametrize(
        ("rows", "returned", "truncated"), [(199, 199, False), (200, 200, False), (201, 200, True)]
    )
    def test_row_limit(self, rows, returned, truncated):
        result = tools.run_query(NUMBERS.format(rows))
        assert result.row_count == len(result.rows) == returned
        assert result.truncated is truncated

    def test_sql_errors_are_useful(self):
        with pytest.raises(tools.ToolFailure, match="order_statu.*Perhaps you meant") as failure:
            tools.run_query("SELECT order_statu FROM orders")
        assert failure.value.error == "sql_error"

    def test_timeout(self, monkeypatch):
        monkeypatch.setattr(db, "STATEMENT_TIMEOUT", "100ms")
        with pytest.raises(tools.ToolFailure) as failure:
            tools.run_query(
                NUMBERS.format(100_000_000).replace("SELECT i FROM", "SELECT sum(i) FROM")
            )
        assert failure.value.error == "timeout"

    def test_rejected_queries_never_reach_the_database(self, monkeypatch):
        monkeypatch.setattr(db, "fetch", lambda *_: pytest.fail("the query was run"))
        with pytest.raises(tools.ToolFailure) as failure:
            tools.run_query("DELETE FROM orders")
        assert failure.value.error == "rejected"

    def test_audit_lines(self, audit):
        tools.run_query(NUMBERS.format(5))
        with pytest.raises(tools.ToolFailure):
            tools.run_query("DROP TABLE orders")
        allowed, rejected = audit()
        assert (allowed["tool"], allowed["verdict"], allowed["row_count"]) == (
            "run_query",
            "allowed",
            5,
        )
        assert allowed["duration_ms"] > 0
        assert rejected["input"] == {"sql": "DROP TABLE orders"}
        assert rejected["verdict"] == "rejected"
        assert rejected["reason"] == "rejected: only SELECT queries are allowed"
        assert rejected["row_count"] is None
