"""Load the staging of one or more days into the silver tables in Redshift.

Run:       uv run --env-file .env python -m trends_vs_news_ar.load --day 2026-12-16
Backfill:  uv run --env-file .env python -m trends_vs_news_ar.load --from 2026-11-06 --to 2026-12-16

Each day is deleted and inserted again, all in one transaction: Redshift does not
enforce primary keys, so this is what keeps a day from being loaded twice.
"""

import argparse
import json
import os
from datetime import date, timedelta

import pandas as pd
import psycopg2

from trends_vs_news_ar.transform import day_path
from trends_vs_news_ar.warehouse import (
    TABLES,
    connect,
    delete_day_sql,
    insert,
    safe_error,
)

# Staging source -> silver table.
SILVER = {
    "news": "silver_news",
    "trends": "silver_google_trends",
    "serpapi": "silver_serpapi_trends",
}


def utc(times: pd.Series) -> pd.Series:
    """Redshift TIMESTAMP has no time zone, so the UTC time goes in without it."""
    return times.dt.tz_convert("UTC").dt.tz_localize(None)


def to_silver(source: str, df: pd.DataFrame) -> pd.DataFrame:
    """The staging table with the columns of its silver table. Local times are dropped."""
    if source == "news":
        df = df.assign(seen_at_utc=utc(df["seen_at_utc"]))
    elif source == "serpapi":
        df = df.assign(
            categories=df["categories"].map(lambda names: json.dumps(list(names))),
            start_utc=utc(df["start_utc"]),
            end_utc=utc(df["end"]),
        )
    return df[list(TABLES[SILVER[source]])]


def python_value(value):
    """psycopg2 only knows Python types: no numpy numbers, NaT or NA."""
    if pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if hasattr(value, "item"):  # numpy number or bool
        return value.item()
    return value


def records(df: pd.DataFrame) -> list[tuple]:
    """The rows as tuples of plain Python values, ready for execute_values."""
    return [
        tuple(python_value(v) for v in row)
        for row in df.astype(object).itertuples(index=False)
    ]


def parse_args(
    argv: list[str] | None = None, description: str = "Load staging days into Redshift."
) -> tuple[list[date], bool]:
    """The days to process, and whether all of them must be there (only with --day)."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--day", type=date.fromisoformat)
    parser.add_argument("--from", dest="first", type=date.fromisoformat)
    parser.add_argument("--to", dest="last", type=date.fromisoformat)
    args = parser.parse_args(argv)
    if args.day and not args.first and not args.last:
        return [args.day], True
    if not args.day and args.first and args.last and args.first <= args.last:
        count = (args.last - args.first).days + 1
        return [args.first + timedelta(days=i) for i in range(count)], False
    parser.error("use --day, or --from and --to, with --from not after --to")


def main(argv: list[str] | None = None) -> None:
    """Load the staging of the given days into Redshift, all or nothing."""
    days, must_all_exist = parse_args(argv)
    paths = {(s, d): day_path(s, d) for s in SILVER for d in days}

    # Everything is checked before connecting, so a missing file loads nothing.
    missing = [p for p in paths.values() if not p.exists()]
    if must_all_exist and missing:
        names = ", ".join(f"{p.parent.name}/{p.name}" for p in missing)
        raise SystemExit(f"Missing staging files: {names}. Nothing loaded.")
    found = {key: path for key, path in paths.items() if path.exists()}
    if not found:
        raise SystemExit("No staging files in that range. Nothing loaded.")
    skipped = [str(d) for d in days if not any(day == d for _, day in found)]
    partial = [p for p in missing if p.stem.removeprefix("date=") not in skipped]
    rows = {
        key: records(to_silver(key[0], pd.read_parquet(path)))
        for key, path in found.items()
    }

    schema = os.environ["REDSHIFT_SCHEMA"]
    try:
        conn = connect()
    except psycopg2.Error as error:
        raise SystemExit(f"Redshift connection failed: {safe_error(error)}") from None
    try:
        with conn.cursor() as cur:
            for (source, day), day_rows in rows.items():
                table = SILVER[source]
                cur.execute(delete_day_sql(schema, table), (day,))
                insert(cur, schema, table, day_rows)
        conn.commit()
    except psycopg2.Error as error:
        conn.rollback()
        raise SystemExit(f"Load failed, nothing changed: {safe_error(error)}") from None
    finally:
        conn.close()

    if skipped:
        print(f"Skipped, no staging files: {', '.join(skipped)}")
    if partial:
        names = ", ".join(f"{p.parent.name}/{p.name}" for p in partial)
        print(f"Loaded without these staging files: {names}")
    for source, table in SILVER.items():
        total = sum(len(r) for (s, _), r in rows.items() if s == source)
        print(f"{table}: {total} rows")


if __name__ == "__main__":
    main()
