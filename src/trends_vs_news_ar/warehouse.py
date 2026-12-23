"""Redshift: connection, the raw, silver and gold tables and batched inserts.

Create the tables:  uv run --env-file .env python -m trends_vs_news_ar.warehouse

Host, user, password and schema never appear in the output, not even in errors.
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg2
from psycopg2 import sql
from psycopg2.extensions import connection
from psycopg2.extras import execute_values

BATCH_SIZE = 1000

# Columns of each table, in insert order. Timestamps are UTC; the day columns are the
# Argentine day. VARCHAR lengths are in bytes: see docs/decisions.md.
TABLES = {
    # The raw files as they are, plus the name of the file each row came from.
    "raw_news": {
        "seen_at": "BIGINT",  # GDELT's YYYYMMDDHHMMSS, in UTC
        "outlet": "VARCHAR(256)",
        "title": "VARCHAR(4096)",
        "url": "VARCHAR(1024)",
        "source_file": "VARCHAR(256)",
    },
    "raw_google_trends": {
        "refresh_date": "VARCHAR(32)",
        "term": "VARCHAR(256)",
        "mejor_puesto": "INTEGER",
        "regiones": "INTEGER",
        "source_file": "VARCHAR(256)",
    },
    "raw_serpapi": {
        "source_file": "VARCHAR(256)",
        "payload": "SUPER",  # the whole JSON of one download
    },
    "silver_news": {
        "date": "DATE",
        "seen_at_utc": "TIMESTAMP",
        "outlet": "VARCHAR(256)",
        "title": "VARCHAR(4096)",
        "url": "VARCHAR(1024)",
    },
    "silver_google_trends": {
        "refresh_date": "DATE",
        "term": "VARCHAR(256)",
        "mejor_puesto": "INTEGER",
        "regiones": "INTEGER",
    },
    "silver_serpapi_trends": {
        "date": "DATE",
        "query": "VARCHAR(256)",
        "active": "BOOLEAN",
        "search_volume": "BIGINT",
        "increase_percentage": "BIGINT",
        "categories": "VARCHAR(1024)",  # JSON list of names
        "start_utc": "TIMESTAMP",
        "end_utc": "TIMESTAMP",  # empty while the trend is active
        "duration_minutes": "INTEGER",  # empty while the trend is active
        "start_date": "DATE",
    },
    # Built in Redshift from silver by sql/build_gold.sql. One row per term, outlet
    # and day: the term columns repeat for every outlet, so never sum them.
    "gold_trend_coverage": {
        "date": "DATE",
        "term": "VARCHAR(256)",
        "outlet": "VARCHAR(256)",
        "trend_rank": "INTEGER",
        "term_source": "VARCHAR(16)",  # 'serpapi' or 'bigquery': the term list used
        "active": "BOOLEAN",
        "search_volume": "BIGINT",
        "increase_percentage": "BIGINT",
        "categories": "VARCHAR(1024)",
        "start_utc": "TIMESTAMP",
        "end_utc": "TIMESTAMP",
        "duration_minutes": "INTEGER",  # empty while the trend is active
        "notes_about_term": "INTEGER",
        "total_outlet_notes_day": "INTEGER",
    },
    # One row per outlet with news that day.
    "gold_outlet_daily": {
        "date": "DATE",
        "outlet": "VARCHAR(256)",
        "total_notes": "INTEGER",  # equals total_outlet_notes_day in the coverage table
        "notes_with_trend": "INTEGER",  # articles matching at least one term, once each
    },
}
DAY_COLUMN = {
    "silver_news": "date",
    "silver_google_trends": "refresh_date",
    "silver_serpapi_trends": "date",
    "gold_trend_coverage": "date",
    "gold_outlet_daily": "date",
}
# Raw tables have no day column: they are sorted and replaced by file.
SORT_COLUMN = {
    **DAY_COLUMN,
    "raw_news": "source_file",
    "raw_google_trends": "source_file",
    "raw_serpapi": "source_file",
}


def table_name(schema: str, table: str) -> sql.Identifier:
    """Quote "schema"."table": the schema starts with a digit, so it needs quotes."""
    return sql.Identifier(schema, table)


def create_table_sql(schema: str, table: str) -> sql.Composed:
    """Build the CREATE TABLE IF NOT EXISTS of a table, with its SORTKEY."""
    columns = [
        sql.SQL("{} {}").format(sql.Identifier(name), sql.SQL(kind))
        for name, kind in TABLES[table].items()
    ]
    # loaded_at says when each row was loaded; the inserts leave it to the default.
    columns.append(
        sql.SQL("{} TIMESTAMP DEFAULT GETDATE()").format(sql.Identifier("loaded_at"))
    )
    return sql.SQL("CREATE TABLE IF NOT EXISTS {} ({}) SORTKEY ({})").format(
        table_name(schema, table),
        sql.SQL(", ").join(columns),
        sql.Identifier(SORT_COLUMN[table]),
    )


def insert_sql(schema: str, table: str) -> sql.Composed:
    """INSERT with the columns listed; loaded_at is left out so it takes its default."""
    return sql.SQL("INSERT INTO {} ({}) VALUES %s").format(
        table_name(schema, table),
        sql.SQL(", ").join(map(sql.Identifier, TABLES[table])),
    )


def delete_day_sql(schema: str, table: str) -> sql.Composed:
    """Build the DELETE of one day of a table; the day goes in as a parameter."""
    return sql.SQL("DELETE FROM {} WHERE {} = %s").format(
        table_name(schema, table), sql.Identifier(DAY_COLUMN[table])
    )


def batches(rows: list[tuple], size: int = BATCH_SIZE) -> Iterator[list[tuple]]:
    """Split the rows into groups of up to `size`, keeping their order."""
    for i in range(0, len(rows), size):
        yield rows[i : i + size]


def connect():
    """Connect with the REDSHIFT_* variables, giving up after 10 seconds."""
    return psycopg2.connect(
        host=os.environ["REDSHIFT_HOST"],
        port=os.environ["REDSHIFT_PORT"],
        dbname=os.environ["REDSHIFT_DB"],
        user=os.environ["REDSHIFT_USER"],
        password=os.environ["REDSHIFT_PASSWORD"],
        connect_timeout=10,
    )


def insert(cur, schema: str, table: str, rows: list[tuple]) -> None:
    """Insert the rows in batches of BATCH_SIZE, one statement per batch."""
    query = insert_sql(schema, table)
    for batch in batches(rows):
        execute_values(cur, query, batch, page_size=len(batch))


def safe_error(error: psycopg2.Error) -> str:
    """Error text without the message: psycopg2 messages can name the host or schema."""
    return f"{type(error).__name__} (code {error.pgcode or 'none'})"


@contextmanager
def redshift(failure: str) -> Iterator[connection]:
    """Open a connection and turn psycopg2 errors into a SystemExit without the message.

    Closing without a commit discards the transaction, so a failed run changes nothing.
    """
    try:
        conn = connect()
    except psycopg2.Error as error:
        raise SystemExit(f"Redshift connection failed: {safe_error(error)}") from None
    try:
        yield conn
    except psycopg2.Error as error:
        raise SystemExit(f"{failure}: {safe_error(error)}") from None
    finally:
        conn.close()


def create_tables() -> None:
    """Create the raw, silver and gold tables if missing. The DAG runs it every day."""
    schema = os.environ["REDSHIFT_SCHEMA"]
    with redshift("Creating tables failed") as conn:
        with conn.cursor() as cur:
            for table in TABLES:
                cur.execute(create_table_sql(schema, table))
        conn.commit()
    print(f"Tables ready: {', '.join(TABLES)}")


if __name__ == "__main__":
    create_tables()
