"""Load the raw files, unmodified, into the raw tables in Redshift.

Run:          uv run --env-file .env python -m trends_vs_news_ar.load_raw
Older files:  uv run --env-file .env python -m trends_vs_news_ar.load_raw --before 2026-12-01
One file:     uv run --env-file .env python -m trends_vs_news_ar.load_raw --only 2026-12-19.json

Raw files never change, so a file whose name is already in its table is skipped.
Everything goes in one transaction: a failed run loads nothing.
"""

import argparse
import csv
import os
from datetime import date
from pathlib import Path

from psycopg2 import sql

from trends_vs_news_ar.paths import RAW_DIR
from trends_vs_news_ar.warehouse import (
    TABLES,
    insert,
    redshift,
    table_name,
)

# Table -> its files, relative to data/raw.
RAW_FILES = {
    "raw_news": "news_*.csv",
    "raw_google_trends": "trends_*.csv",
    "raw_serpapi": "serpapi/*.json",
}


def file_date(path: Path) -> date:
    """Return the date in the name: a CSV's end date, a JSON's download date."""
    if path.suffix == ".csv":  # news_2026-12-12_2026-12-13.csv
        return date.fromisoformat(path.stem.split("_")[2])
    return date.fromisoformat(path.stem[:10])  # 2026-12-12_48h.json


def raw_files(before: date | None = None) -> dict[str, list[Path]]:
    """List the files of each raw table; only those dated before `before`, if given."""
    return {
        table: sorted(
            path
            for path in RAW_DIR.glob(pattern)
            if before is None or file_date(path) < before
        )
        for table, pattern in RAW_FILES.items()
    }


def csv_rows(path: Path, table: str) -> list[tuple]:
    """Return the rows as written, plus the file name. Empty fields become NULL."""
    columns = [c for c in TABLES[table] if c != "source_file"]
    numbers = {c for c in columns if TABLES[table][c] in ("INTEGER", "BIGINT")}
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        if header != columns:
            raise ValueError(f"{path.name}: expected columns {columns}, got {header}")
        return [
            tuple(
                None if value == "" else int(value) if column in numbers else value
                for column, value in zip(columns, row, strict=True)
            )
            + (path.name,)
            for row in reader
        ]


def serpapi_sql(schema: str) -> sql.Composed:
    """INSERT of one SerpApi download: its name and the whole JSON, parsed to SUPER."""
    return sql.SQL("INSERT INTO {} ({}, {}) VALUES (%s, JSON_PARSE(%s))").format(
        table_name(schema, "raw_serpapi"),
        sql.Identifier("source_file"),
        sql.Identifier("payload"),
    )


def loaded_files(cur, schema: str, table: str) -> set[str]:
    """Return the names of the files already loaded into a raw table."""
    cur.execute(
        sql.SQL("SELECT DISTINCT {} FROM {}").format(
            sql.Identifier("source_file"), table_name(schema, table)
        )
    )
    return {row[0] for row in cur.fetchall()}


def load_raw(
    conn, schema: str, files: dict[str, list[Path]]
) -> dict[str, tuple[int, int, int]]:
    """Load the files not yet in their tables, in one transaction.

    Returns, per table: files loaded, files skipped and rows inserted.
    """
    summary = {}
    try:
        with conn.cursor() as cur:
            for table, paths in files.items():
                done = loaded_files(cur, schema, table)
                pending = [p for p in paths if p.name not in done]
                rows = 0
                for path in pending:
                    if table == "raw_serpapi":
                        text = path.read_text(encoding="utf-8")
                        cur.execute(serpapi_sql(schema), (path.name, text))
                        rows += 1
                    else:
                        file_rows = csv_rows(path, table)
                        insert(cur, schema, table, file_rows)
                        rows += len(file_rows)
                summary[table] = (len(pending), len(paths) - len(pending), rows)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return summary


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Read --before or --only; without them every pending file is loaded."""
    parser = argparse.ArgumentParser(description="Load the raw files into Redshift.")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument(
        "--before",
        type=date.fromisoformat,
        help="only files whose date is before this one (YYYY-MM-DD)",
    )
    choice.add_argument(
        "--only",
        metavar="FILE_NAME",
        help="only this raw file, by name; it must exist and not be loaded yet",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Load the pending raw files into Redshift, all in one transaction."""
    args = parse_args(argv)
    files = raw_files(args.before)
    if args.only:
        files = {
            t: [p for p in paths if p.name == args.only] for t, paths in files.items()
        }
        if not any(files.values()):
            raise SystemExit(f"{args.only} is not a raw file. Nothing loaded.")
    schema = os.environ["REDSHIFT_SCHEMA"]
    with redshift("Raw load failed, nothing changed") as conn:
        summary = load_raw(conn, schema, files)

    # An already loaded file is skipped, so nothing was written.
    if args.only and any(skipped for _, skipped, _ in summary.values()):
        raise SystemExit(f"{args.only} is already loaded. Nothing loaded.")
    for table, (loaded, skipped, rows) in summary.items():
        print(f"{table}: {loaded} files loaded, {skipped} skipped, {rows} rows")


if __name__ == "__main__":
    main()
