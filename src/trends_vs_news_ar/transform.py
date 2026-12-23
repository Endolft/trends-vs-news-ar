"""Build the staging of one or more days from the raw tables in Redshift.

Run:       uv run --env-file .env python -m trends_vs_news_ar.transform --day 2026-12-16
Backfill:  uv run --env-file .env python -m trends_vs_news_ar.transform --from 2026-12-06 --to 2026-12-16

One Parquet file per source and day. data/raw is only where downloads land: load_raw
copies it to Redshift first.
"""

import argparse
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from trends_vs_news_ar.frames import combine, serpapi_by_day
from trends_vs_news_ar.paths import STAGING_DIR
from trends_vs_news_ar.read_raw import read_raw
from trends_vs_news_ar.schemas import NEWS, SERPAPI, TRENDS, check
from trends_vs_news_ar.staging import clean_news, clean_serpapi, clean_trends
from trends_vs_news_ar.storage import save_parquet

# The column with the day of each source.
DAY_COLUMN = {"news": "date", "trends": "refresh_date", "serpapi": "date"}
# A fixed row order, so the same day always gives the same file.
SORT_BY = {
    "news": ["seen_at", "url"],
    "trends": ["refresh_date", "term"],
    "serpapi": ["date", "query", "start"],
}
SCHEMAS = {"news": NEWS, "trends": TRENDS, "serpapi": SERPAPI}


def day_path(source: str, day: date) -> Path:
    """Where the staging of one source and day lives: staging/news/date=2026-12-16.parquet."""
    return STAGING_DIR / source / f"date={day}.parquet"


def rows_of_day(df: pd.DataFrame, source: str, day: date) -> pd.DataFrame:
    """Return the rows of one day in a fixed order, so the file never changes."""
    rows = df[df[DAY_COLUMN[source]] == day]
    return rows.sort_values(SORT_BY[source], ignore_index=True)


def load_clean() -> dict[str, pd.DataFrame]:
    """Read the raw tables and clean the three sources, all days at once.

    Duplicates between files are dropped first, as the history did, so a single day
    comes out the same as it did in the history.
    """
    news_raw, trends_raw, downloads = read_raw()
    news = combine([news_raw], key=["url"], sort_by=["seen_at", "title"])
    trends = combine(
        [trends_raw], key=["refresh_date", "term"], sort_by=["refresh_date", "term"]
    )
    return {
        "news": clean_news(news),
        "trends": clean_trends(trends),
        "serpapi": clean_serpapi(serpapi_by_day(downloads)),
    }


def parse_args(argv: list[str] | None = None) -> list[date]:
    """Turn --day, or --from and --to, into the list of days to build."""
    parser = argparse.ArgumentParser(description="Build the staging of some days.")
    parser.add_argument("--day", type=date.fromisoformat)
    parser.add_argument("--from", dest="first", type=date.fromisoformat)
    parser.add_argument("--to", dest="last", type=date.fromisoformat)
    args = parser.parse_args(argv)
    if args.day and not args.first and not args.last:
        return [args.day]
    if not args.day and args.first and args.last and args.first <= args.last:
        count = (args.last - args.first).days + 1
        return [args.first + timedelta(days=i) for i in range(count)]
    parser.error("use --day, or --from and --to, with --from not after --to")


def main(argv: list[str] | None = None) -> None:
    """Build the staging of the given days, writing nothing if a day has no rows."""
    days = parse_args(argv)
    tables = load_clean()

    # Every day is checked before anything is written, so a missing day leaves
    # no half-done files behind.
    files = {}
    for day in days:
        for source, df in tables.items():
            rows = rows_of_day(df, source, day)
            if rows.empty:
                raise SystemExit(f"{source}: no rows for {day}, nothing written")
            check(rows, SCHEMAS[source], source)
            files[day_path(source, day)] = rows

    for path, rows in files.items():
        save_parquet(rows, path)
    print(f"Staging written for {len(days)} days: {days[0]} to {days[-1]}")


if __name__ == "__main__":
    main()
