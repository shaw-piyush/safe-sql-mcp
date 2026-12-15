#!/usr/bin/env bash
# connect as agent_ro and check that it can read, and can't do anything else
set -uo pipefail
cd "$(dirname "$0")/.."

if [[ -f .env ]]; then
    set -a
    # shellcheck disable=SC1091
    source .env
    set +a
fi

# use a local psql if there is one, otherwise the one in the db container
if command -v psql >/dev/null; then
    url=$DATABASE_URL_READONLY
    psql=(psql)
else
    # by service name, because the image doesn't ask for a password on 127.0.0.1
    url="postgresql://agent_ro:${AGENT_RO_PASSWORD}@db:5432/olist"
    psql=(docker compose exec -T db psql)
fi

failures=0

query() { # query <url>, SQL on stdin
    "${psql[@]}" "$1" --no-psqlrc --quiet --tuples-only --no-align \
        --set ON_ERROR_STOP=1 --set VERBOSITY=verbose 2>&1
}

report() { # report <ok|FAIL> <label> <detail>
    [[ $1 == ok ]] || failures=$((failures + 1))
    printf '%-5s %-34s %s\n' "$1" "$2" "$3"
}

allowed() { # allowed <label> <sql>
    local out
    if out=$(query "$url" <<<"$2"); then
        report ok "$1" "$out"
    else
        report FAIL "$1" "$out"
    fi
}

# must fail with this exact SQLSTATE; rolled back in case it doesn't fail
blocked() { # blocked <label> <sqlstate> <sql>
    local out
    if out=$(query "$url" <<<"BEGIN; $3; ROLLBACK;"); then
        report FAIL "$1" "was allowed"
    elif [[ $out == *"ERROR:  $2:"* ]]; then
        report ok "$1" "$(grep -m1 -o 'ERROR: .*' <<<"$out")"
    else
        report FAIL "$1" "expected $2, got: $out"
    fi
}

writes=(
    "INSERT|INSERT INTO product_category_name_translation VALUES ('x', 'x')"
    "UPDATE|UPDATE orders SET order_status = 'x'"
    "DELETE|DELETE FROM order_reviews"
    "TRUNCATE|TRUNCATE order_reviews"
    "DROP TABLE|DROP TABLE order_reviews"
    "CREATE TABLE|CREATE TABLE x (i int)"
    "CREATE TEMP TABLE|CREATE TEMP TABLE x (i int)"
    "large object|SELECT lo_from_bytea(0, 'x')"
)

echo "reads"
allowed "session user" "SELECT session_user"
allowed "SELECT count(*) FROM orders" "SELECT count(*) FROM orders"

echo
echo "writes, role defaults"
for w in "${writes[@]}"; do
    case ${w%%|*} in
        # postgres checks the function grant before the transaction mode
        "large object") blocked "${w%%|*}" 42501 "${w#*|}" ;;
        *) blocked "${w%%|*}" 25006 "${w#*|}" ;;
    esac
done

# 42501 is "insufficient privilege": here only the grants are left to stop the write
echo
echo "writes, read-only mode switched off"
for w in "${writes[@]}"; do
    blocked "${w%%|*}" 42501 "SET TRANSACTION READ WRITE; ${w#*|}"
done

echo
echo "limits"
blocked "SELECT pg_sleep(10)" 57014 "SELECT pg_sleep(10)"
out=$(query "${url%/*}/postgres" <<<"SELECT 1")
if [[ $out == *"permission denied for database"* ]]; then
    report ok "connect to another database" "$(grep -o 'permission denied for database.*' <<<"$out")"
else
    report FAIL "connect to another database" "$out"
fi

echo
echo "three-table join (orders, order_items, products), limit 2000 ms"
out=$(query "$url" <<'SQL'
\timing on
SELECT p.product_category_name, count(DISTINCT o.order_id), sum(i.price)
FROM orders o
JOIN order_items i USING (order_id)
JOIN products p USING (product_id)
WHERE o.order_status = 'delivered'
GROUP BY p.product_category_name
ORDER BY sum(i.price) DESC;
SQL
)
ms=$(sed -n 's/^Time: \([0-9]*\)\..*/\1/p' <<<"$out")
if [[ -n $ms && $ms -lt 2000 ]]; then
    report ok "join" "${ms} ms, $(grep -c '|' <<<"$out") rows"
else
    report FAIL "join" "$out"
fi

echo
if ((failures > 0)); then
    echo "$failures check(s) failed"
    exit 1
fi
echo "all checks passed"
