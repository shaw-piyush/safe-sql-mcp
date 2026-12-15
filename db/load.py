"""Create the schema and load the Olist CSVs into it."""

import csv
import os
import sys
from pathlib import Path

import psycopg
from psycopg import sql

DB_DIR = Path(__file__).parent
DATA_DIR = DB_DIR / "data"
DATASET_URL = "https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce"

# parents before children, for the foreign keys
TABLES = {
    "customers": "olist_customers_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "product_category_name_translation": "product_category_name_translation.csv",
    "products": "olist_products_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
}


def run_file(conn: psycopg.Connection, name: str) -> None:
    conn.execute((DB_DIR / name).read_bytes())


def copy_csv(conn: psycopg.Connection, table: str, path: Path) -> int:
    """Stream one CSV into its table and return the number of rows loaded."""
    with path.open("rb") as f, conn.cursor() as cur:
        # utf-8-sig because the translation file starts with a BOM
        header = f.readline().decode("utf-8-sig")
        columns = next(csv.reader([header]))
        query = sql.SQL("COPY {} ({}) FROM STDIN (FORMAT csv)").format(
            sql.Identifier(table),
            sql.SQL(", ").join(map(sql.Identifier, columns)),
        )
        with cur.copy(query) as copy:
            while chunk := f.read(1 << 16):
                copy.write(chunk)
        return cur.rowcount


def main() -> None:
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set; copy .env.example to .env and run `make load`")
    missing = [name for name in TABLES.values() if not (DATA_DIR / name).is_file()]
    if missing:
        sys.exit(f"missing from {DATA_DIR}: {', '.join(missing)}\ndownload from {DATASET_URL}")

    # one transaction, so a failed load leaves the previous data in place
    with psycopg.connect(url) as conn:
        conn.execute(
            sql.SQL("DROP TABLE IF EXISTS {}").format(
                sql.SQL(", ").join(map(sql.Identifier, TABLES))
            )
        )
        run_file(conn, "schema.sql")
        for table, filename in TABLES.items():
            print(f"{table:<35}{copy_csv(conn, table, DATA_DIR / filename):>10,}", flush=True)
        run_file(conn, "indexes.sql")
        run_file(conn, "comments.sql")
        conn.execute("ANALYZE")


if __name__ == "__main__":
    main()
