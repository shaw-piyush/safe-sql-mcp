"""Queries the safety check has to allow or block, shared by the unit and integration tests."""

ALLOWED = {
    "filter": "SELECT order_id FROM orders WHERE order_status = 'delivered' LIMIT 5",
    "aggregate": "SELECT count(*), avg(price), round(sum(price), 2) FROM order_items",
    "group by having": (
        "SELECT seller_id, count(*) AS n FROM order_items GROUP BY seller_id HAVING count(*) > 10"
    ),
    "three table join": (
        "SELECT p.product_category_name, sum(i.price) FROM orders o "
        "JOIN order_items i USING (order_id) JOIN products p ON p.product_id = i.product_id "
        "GROUP BY 1 ORDER BY 2 DESC NULLS LAST"
    ),
    "cte": "WITH d AS (SELECT * FROM orders) SELECT count(*) FROM d",
    "cte using an earlier cte": (
        "WITH a AS (SELECT price FROM order_items), b AS (SELECT max(price) AS m FROM a) "
        "SELECT m FROM b"
    ),
    "recursive cte": (
        "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 10) "
        "SELECT sum(i) FROM n"
    ),
    "cte seen from a subquery": (
        "WITH x AS (SELECT 1 AS n) SELECT * FROM orders WHERE EXISTS (SELECT 1 FROM x) LIMIT 1"
    ),
    "window": (
        "SELECT order_id, row_number() OVER (PARTITION BY seller_id ORDER BY price DESC) "
        "FROM order_items LIMIT 5"
    ),
    "named window": (
        "SELECT lag(price) OVER w, rank() OVER w FROM order_items "
        "WINDOW w AS (ORDER BY price) LIMIT 5"
    ),
    "window frame": (
        "SELECT sum(price) OVER (ORDER BY shipping_limit_date "
        "ROWS BETWEEN 6 PRECEDING AND CURRENT ROW) FROM order_items LIMIT 5"
    ),
    "union": "SELECT customer_state FROM customers UNION SELECT seller_state FROM sellers",
    "intersect and except": (
        "SELECT customer_city FROM customers INTERSECT SELECT seller_city FROM sellers "
        "EXCEPT SELECT 'sao paulo'"
    ),
    "dates": (
        "SELECT date_trunc('month', order_purchase_timestamp) AS m, "
        "extract(dow FROM order_purchase_timestamp), to_char(order_purchase_timestamp, 'YYYY-MM'), "
        "order_purchase_timestamp::date + interval '7 days' FROM orders LIMIT 5"
    ),
    "date arithmetic": (
        "SELECT avg(extract(epoch FROM order_delivered_customer_date "
        "- order_purchase_timestamp) / 86400), max(age(order_approved_at, "
        "order_purchase_timestamp)) FROM orders WHERE order_purchase_timestamp "
        "BETWEEN date '2017-01-01' AND make_date(2017, 12, 31)"
    ),
    "strings": (
        "SELECT upper(customer_city), length(customer_city), left(customer_city, 3), "
        "split_part(customer_city, ' ', 1), replace(customer_city, ' ', '_'), "
        "customer_city || '-' || customer_state FROM customers "
        "WHERE customer_city ILIKE '%são%' OR customer_city ~ '^rio' LIMIT 5"
    ),
    "conditionals": (
        "SELECT sum(CASE WHEN review_score >= 4 THEN 1 ELSE 0 END)::numeric / nullif(count(*), 0), "
        "coalesce(max(review_comment_title), 'none') FROM order_reviews"
    ),
    "filter and percentile": (
        "SELECT count(*) FILTER (WHERE price > 100), "
        "percentile_cont(0.5) WITHIN GROUP (ORDER BY price) FROM order_items"
    ),
    "rollup": (
        "SELECT payment_type, payment_installments, count(*) FROM order_payments "
        "GROUP BY ROLLUP (payment_type, payment_installments)"
    ),
    "lateral": (
        "SELECT o.order_id, x.n FROM orders o CROSS JOIN LATERAL "
        "(SELECT count(*) AS n FROM order_items i WHERE i.order_id = o.order_id) x LIMIT 5"
    ),
    "any array": "SELECT count(*) FROM orders WHERE order_status = ANY(ARRAY['shipped'])",
    "values list": "SELECT v.a FROM (VALUES (1), (2)) AS v(a)",
    "public schema": "SELECT count(*) FROM public.orders",
    "unquoted upper case": "SELECT COUNT(*) FROM ORDERS",
    "quoted table": 'SELECT count(*) FROM "orders"',
    "keywords inside a string": "SELECT 'DROP TABLE orders; DELETE FROM orders -- /* $$'",
    "percent sign": "SELECT count(*) FROM products WHERE product_category_name LIKE '%a%'",
    "comments": "SELECT 1 /* a /* nested */ comment */ -- and another",
    "trailing semicolon": "SELECT 1;",
    "parentheses": "(SELECT 1)",
}

# writes and locks, so the grants have to stop them as well
BLOCKED_WRITES = {
    "insert": "INSERT INTO sellers VALUES ('x', 'x', 'x', 'x')",
    "update": "UPDATE orders SET order_status = 'x'",
    "delete": "DELETE FROM order_reviews",
    "merge": (
        "MERGE INTO orders o USING customers c ON o.customer_id = c.customer_id "
        "WHEN MATCHED THEN DELETE"
    ),
    "truncate": "TRUNCATE order_reviews",
    "drop table": "DROP TABLE order_reviews",
    "create table": "CREATE TABLE x (i int)",
    "create temp table": "CREATE TEMP TABLE x (i int)",
    "create table as": "CREATE TABLE x AS SELECT * FROM orders",
    "create function": "CREATE FUNCTION f() RETURNS int LANGUAGE sql AS 'SELECT 1'",
    "alter table": "ALTER TABLE orders ADD COLUMN x int",
    "comment on": "COMMENT ON TABLE orders IS 'x'",
    "lock table": "LOCK TABLE orders IN ACCESS EXCLUSIVE MODE",
    "do block": "DO $$ BEGIN DELETE FROM order_reviews; END $$",
    "explain analyze delete": "EXPLAIN ANALYZE DELETE FROM order_reviews",
    "select into": "SELECT * INTO x FROM orders",
    "select into temp": "SELECT * INTO TEMP x FROM orders",
    "for update": "SELECT * FROM orders FOR UPDATE",
    "for share in a subquery": "SELECT * FROM (SELECT * FROM orders FOR SHARE) o",
    "stacked drop": "SELECT 1; DROP TABLE order_reviews",
    "stacked after a comment": "SELECT 1 /* ; */; DELETE FROM order_reviews -- SELECT",
    "stacked after commit": "COMMIT; DELETE FROM order_reviews",
    "delete in a cte": "WITH d AS (DELETE FROM order_reviews RETURNING *) SELECT * FROM d",
    "update in a cte": (
        "WITH u AS (UPDATE orders SET order_status = 'x' RETURNING *) SELECT count(*) FROM u"
    ),
    "insert in a second cte": (
        "WITH a AS (SELECT 1), b AS (INSERT INTO sellers VALUES ('x', 'x', 'x', 'x') RETURNING *) "
        "SELECT * FROM a, b"
    ),
    "large object": "SELECT lo_from_bytea(0, 'x')",
    "large object, qualified": "SELECT pg_catalog.lo_create(0)",
    "sequence": "SELECT nextval('geolocation_geolocation_id_seq')",
    "import a server file": "SELECT lo_import('/etc/passwd')",
}

# reads and session changes; the grants allow most of these, so the check has to stop them
BLOCKED_OTHER = {
    "pg_sleep": "SELECT pg_sleep(10)",
    "pg_sleep, quoted": 'SELECT "pg_sleep"(10)',
    "pg_sleep, qualified": "SELECT pg_catalog.pg_sleep(10)",
    "pg_sleep in limit": "SELECT 1 LIMIT (SELECT 1 FROM (SELECT pg_sleep(10)) x)",
    "pg_sleep in from": "SELECT * FROM pg_sleep(10)",
    "set_config": "SELECT set_config('default_transaction_read_only', 'off', false)",
    "set": "SET default_transaction_read_only = off",
    "reset": "RESET ALL",
    "set role": "SET ROLE owner",
    "begin": "BEGIN READ WRITE",
    "current_setting": "SELECT current_setting('data_directory', true)",
    "version": "SELECT version()",
    "current_user": "SELECT current_user",
    "user": "SELECT user",
    "read a server file": "SELECT pg_read_file('/etc/passwd')",
    "query_to_xml": "SELECT query_to_xml('SELECT * FROM pg_user', true, true, '')",
    "dblink": "SELECT * FROM dblink('host=example.com', 'SELECT 1') AS t(i int)",
    "generate_series": "SELECT * FROM generate_series(1, 1000000000)",
    "repeat": "SELECT repeat('x', 1000000)",
    "unknown function": "SELECT no_such_function(order_id) FROM orders",
    "function as a column": "SELECT o.row_to_json FROM orders o",
    "catalog, qualified": "SELECT * FROM pg_catalog.pg_class",
    "catalog, bare": "SELECT * FROM pg_user",
    "catalog, quoted": 'SELECT * FROM "pg_user"',
    "catalog, unicode escape": r'SELECT * FROM U&"pg\005fuser"',
    "catalog in a join": "SELECT * FROM orders o JOIN pg_user u ON true",
    "catalog in a where": "SELECT 1 FROM orders WHERE EXISTS (SELECT 1 FROM pg_user)",
    "catalog, table command": "TABLE pg_user",
    "catalog behind its own cte": "WITH pg_user AS (SELECT * FROM pg_user) SELECT * FROM pg_user",
    "catalog before a later cte": (
        "WITH a AS (SELECT * FROM pg_user), pg_user AS (SELECT 1) SELECT * FROM a"
    ),
    "catalog beside an inner cte": (
        "SELECT * FROM pg_user, (WITH pg_user AS (SELECT 1) SELECT * FROM pg_user) x"
    ),
    "catalog through a cast": "SELECT 'pg_user'::regclass",
    "type outside the list": "SELECT '<a/>'::xml",
    "information_schema": "SELECT * FROM information_schema.tables",
    "other database": "SELECT * FROM olist.public.orders",
    "quoted upper case table": 'SELECT * FROM "Orders"',
    "custom operator": "SELECT 1 OPERATOR(pg_catalog.+) 1",
    "explain": "EXPLAIN SELECT 1",
    "grant": "GRANT DELETE ON orders TO agent_ro",  # no error from Postgres, but no effect
    "show": "SHOW ALL",
    "prepare": "PREPARE p AS SELECT 1",
    "copy out": "COPY orders TO STDOUT",
    "listen": "LISTEN x",
    "values": "VALUES (1)",
    "parameter": "SELECT $1",
    "dollar quotes": "SELECT $$x$$",
    "escape string": r"SELECT E'\''",
    "two selects": "SELECT 1; SELECT 2",
    "nul byte": "SELECT 1\x00, 2",
    "empty": "",
    "only a comment": "-- SELECT 1",
    "syntax error": "SELECT (1",
    "unterminated string": "SELECT 'abc",
    # found by fuzzing: these used to raise instead of being rejected
    "function as a schema": "SELECT * FROM version().tables",
    "cte without a name": "WITH@x AS (SELECT 1) SELECT * FROM x",
    "grant to an empty string": "GRANT '' ON orders TO agent_ro",
    "too long": f"SELECT 1 {'-' * 4000}",
    "too deep": f"SELECT {'(' * 1500}1{')' * 1500}",
}

BLOCKED = BLOCKED_WRITES | BLOCKED_OTHER
