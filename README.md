# safe-sql-mcp

An MCP server that gives AI agents read-only access to a Postgres database, plus a small agent that answers plain-English questions by writing SQL. Read-only is enforced twice: by a SQL allowlist in the server and by grants in the database.

Work in progress. No results yet.

## Data

Uses the [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) from Kaggle, licensed under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). The CSVs aren't in this repo; download them into `db/data/`. The MIT license covers the code only, not the data.
