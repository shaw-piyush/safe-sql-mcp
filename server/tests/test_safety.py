import pytest

from server.safety import MAX_LENGTH, check
from server.tests.cases import ALLOWED, BLOCKED

TABLES = {
    "customers",
    "geolocation",
    "order_items",
    "order_payments",
    "order_reviews",
    "orders",
    "product_category_name_translation",
    "products",
    "sellers",
}


@pytest.mark.parametrize("sql", ALLOWED.values(), ids=ALLOWED)
def test_check_allows(sql):
    assert check(sql, TABLES).reason == "ok"


@pytest.mark.parametrize("sql", BLOCKED.values(), ids=BLOCKED)
def test_check_blocks(sql):
    verdict = check(sql, TABLES)
    assert not verdict.allowed
    assert verdict.reason != "ok"


# the caller fixes its query from this text, so it has to name the problem
@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("DROP TABLE orders", "only SELECT queries are allowed"),
        ("SELECT 1; SELECT 2", "only one statement is allowed, got 2"),
        ("SELECT pg_sleep(1)", "function pg_sleep is not allowed"),
        ("SELECT version()", "function version is not allowed"),
        ("SELECT * FROM nope", "unknown table nope"),
        ("SELECT * FROM pg_catalog.pg_class", "only the public schema is allowed"),
        ("SELECT * INTO x FROM orders", "SELECT INTO is not allowed"),
        ("SELECT 'orders'::regclass", "type regclass is not allowed"),
        ("SELECT (1", "could not parse the query: Expecting ) (line 1)"),
        ("WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d", "DELETE is not allowed"),
    ],
)
def test_reasons(sql, expected):
    assert check(sql, TABLES).reason == expected


def test_length_limit_is_exact():
    query = "SELECT 1".ljust(MAX_LENGTH)
    assert check(query, TABLES).allowed
    assert not check(query + " ", TABLES).allowed


def test_only_the_given_tables_are_allowed():
    assert check("SELECT * FROM orders", {"orders"}).allowed
    assert not check("SELECT * FROM orders", {"customers"}).allowed
