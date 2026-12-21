"""Build the gold tables in Redshift from the silver ones, one day at a time.

Run:       uv run --env-file .env python -m trends_vs_news_ar.build_gold --day 2026-12-16
Backfill:  uv run --env-file .env python -m trends_vs_news_ar.build_gold --from 2026-11-06 --to 2026-12-16

Each day is deleted from every gold table and built again with the INSERT ... SELECT
statements in sql/build_gold.sql, all in one transaction.
"""

import os
import re
from datetime import date
from pathlib import Path

import psycopg2
from psycopg2 import sql

from trends_vs_news_ar.load import parse_args
from trends_vs_news_ar.paths import SQL_DIR
from trends_vs_news_ar.warehouse import (
    DAY_COLUMN,
    TABLES,
    connect,
    delete_day_sql,
    safe_error,
    table_name,
)

SQL_FILE = SQL_DIR / "build_gold.sql"
# Built in this order: gold_outlet_daily reads the terms of the day from the coverage
# rows just built, so both tables use the same term list.
GOLD = ["gold_trend_coverage", "gold_outlet_daily"]
# A day is built only if both have rows. SerpApi is optional: without complete
# SerpApi data the terms come from BigQuery and the SerpApi columns stay empty.
REQUIRED = ["silver_news", "silver_google_trends"]


def load_statements(path: Path = SQL_FILE) -> dict[str, str]:
    """The INSERT ... SELECT of each gold table in the SQL file, by table name."""
    statements = {}
    targets = []
    for text in path.read_text(encoding="utf-8").split(";"):
        target = re.search(r"INSERT INTO \{(\w+)\}", text)
        if target:
            targets.append(target.group(1))
            statements[target.group(1)] = text.strip()
    if sorted(targets) != sorted(GOLD):
        raise ValueError(f"{path.name} must have exactly one INSERT for each of {GOLD}")
    return statements


def statement_sql(text: str, schema: str) -> sql.Composed:
    """The statement with every {table} replaced by its quoted "schema"."table"."""
    return sql.SQL(text).format(**{t: table_name(schema, t) for t in TABLES})


def silver_days(cur, schema: str, first: date, last: date) -> set[date]:
    """Days between first and last with rows in every required silver table."""
    ready = None
    for table in REQUIRED:
        column = sql.Identifier(DAY_COLUMN[table])
        cur.execute(
            sql.SQL("SELECT DISTINCT {} FROM {} WHERE {} BETWEEN %s AND %s").format(
                column, table_name(schema, table), column
            ),
            (first, last),
        )
        days = {row[0] for row in cur.fetchall()}
        ready = days if ready is None else ready & days
    return ready


def build_gold(conn, schema: str, days: list[date]) -> dict[str, int]:
    """Delete and rebuild the days in every gold table, in one transaction.

    Returns the rows inserted per table. On an error nothing is kept.
    """
    statements = {t: statement_sql(s, schema) for t, s in load_statements().items()}
    rows = dict.fromkeys(GOLD, 0)
    try:
        with conn.cursor() as cur:
            for day in days:
                for table in GOLD:
                    cur.execute(delete_day_sql(schema, table), (day,))
                    cur.execute(statements[table], {"day": day})
                    rows[table] += cur.rowcount
        conn.commit()
    except psycopg2.Error:
        conn.rollback()
        raise
    return rows


def main(argv: list[str] | None = None) -> None:
    """Build the gold tables for the given days, all or nothing."""
    days, must_all_exist = parse_args(argv, "Build the gold tables in Redshift.")
    schema = os.environ["REDSHIFT_SCHEMA"]
    try:
        conn = connect()
    except psycopg2.Error as error:
        raise SystemExit(f"Redshift connection failed: {safe_error(error)}") from None
    try:
        with conn.cursor() as cur:
            ready = silver_days(cur, schema, days[0], days[-1])
        skipped = [str(d) for d in days if d not in ready]
        if must_all_exist and skipped:
            raise SystemExit(
                f"No news or trends rows in silver for {skipped[0]}. Nothing built."
            )
        todo = [d for d in days if d in ready]
        if not todo:
            raise SystemExit("No days with silver rows in that range. Nothing built.")
        rows = build_gold(conn, schema, todo)
    except psycopg2.Error as error:
        raise SystemExit(
            f"Build failed, nothing changed: {safe_error(error)}"
        ) from None
    finally:
        conn.close()

    if skipped:
        print(f"Skipped, no news or trends rows in silver: {', '.join(skipped)}")
    for table, count in rows.items():
        print(f"{table}: {count} rows")


if __name__ == "__main__":
    main()
