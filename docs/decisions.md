# Design decisions

Each entry says what was decided, what was rejected, and why.

## D1. Pin `sqlglot` and `mcp` to exact versions

The safety checks depend on the shape of the syntax tree sqlglot produces, and sqlglot changes node types between releases. Pinning with `==` instead of a range means an upgrade is a deliberate edit, followed by a full run of the safety tests. `mcp` is pinned the same way because its server API already changed once (FastMCP in 1.x became MCPServer in 2.x). Everything else has a lower bound only; `uv.lock` holds the exact versions.

## D2. Pin GitHub Actions to commit SHAs

CI references `actions/checkout` and `astral-sh/setup-uv` by full commit SHA, with the version in a comment, instead of a tag like `v7`. Whoever controls an action's repo can move a tag to new code, as happened in the 2025 `tj-actions/changed-files` compromise; a SHA can't be moved. The cost is bumping two SHAs by hand now and then.

## D3. Use a plain uv app layout, no build backend

`server`, `agent`, `evals` and `db` are top-level directories imported from the repo root (pytest uses `pythonpath = ["."]`, and the agent runs as `python -m agent`). The project itself is never installed as a package. A `src/` layout with a build backend was the alternative, but it adds packaging steps and buys nothing here, since nothing gets published.

## D4. The grants are the real second layer

`agent_ro` has `SELECT` on the tables and nothing else, so a write fails even if the SQL check lets it through. Its `default_transaction_read_only` and `statement_timeout` settings are conveniences, not protection: any session can switch them off with `SET` or `set_config`. Relying on the read-only setting was the alternative, and it looks just as safe in a quick test because it hides a missing grant. So `db/verify_roles.sh` runs every write a second time in a read-write transaction and passes only if Postgres answers "insufficient privilege".

## D5. Revoke the large object functions

Postgres lets any role create large objects, so with read-only mode off, a role that only had `SELECT` could still store data with `lo_from_bytea`. `db/roles.sql` takes `EXECUTE` on the writing functions away from `PUBLIC`; leaving this to the SQL check would have made that check the only layer. One gap can't be closed with grants: a role can always change its own password and settings with `ALTER ROLE`. That doesn't touch the data, and the SQL check only lets `SELECT` through.

## D6. Composite key for reviews, surrogate key for geolocation

`review_id` looks like a key but 789 of them appear on more than one order, so the key is `(review_id, order_id)`. `geolocation` has no usable key: 261,831 of its 1,000,163 rows repeat an earlier row exactly, so it gets a generated `geolocation_id`. Removing the duplicates was the alternative for both, but then row counts would no longer match the source.

## D7. No foreign key from products to the category translation

Two categories, covering 13 products, have no row in `product_category_name_translation`. A foreign key would mean adding made-up translations or blanking those categories, and both change the source data. The gap is described in the column comment instead, since an inner join drops those products without any error.

## D8. Rebuild everything on each load, in one transaction

`db/load.py` drops and recreates all tables, so the result depends only on the SQL files and the CSVs, not on what was there before. Truncating and reloading was the alternative, but it would miss changes to the schema, indexes or comments. If any step fails, the transaction rolls back and the previous data stays. Default privileges give `agent_ro` its `SELECT` on the new tables, so a reload needs no superuser.
