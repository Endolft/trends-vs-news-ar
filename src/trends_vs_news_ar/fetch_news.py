"""Download Argentine news from GDELT (BigQuery) in small date chunks.

A month-long CSV downloaded from the BigQuery console was missing rows, apparently
truncated by its size limit. Each chunk is fetched through the API instead and
saved to its own file in data/raw.

Estimate only:  uv run --env-file .env python -m trends_vs_news_ar.fetch_news
Download:       uv run --env-file .env python -m trends_vs_news_ar.fetch_news --download
"""

import argparse
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd
from google.cloud import bigquery

from trends_vs_news_ar.paths import RAW_DIR

CHUNK_DAYS = 5
MAX_BYTES_PER_CHUNK = 5 * 10**9

# @start and @end are both inclusive.
QUERY = """
SELECT
  DATE AS seen_at,
  SourceCommonName AS outlet,
  REGEXP_EXTRACT(Extras, r'<PAGE_TITLE>(.*?)</PAGE_TITLE>') AS title,
  DocumentIdentifier AS url
FROM `gdelt-bq.gdeltv2.gkg_partitioned`
WHERE _PARTITIONTIME >= TIMESTAMP(@start)
  AND _PARTITIONTIME < TIMESTAMP(DATE_ADD(@end, INTERVAL 1 DAY))
  AND SourceCommonName IN (
    SELECT Domain
    FROM `gdelt-bq.extra.sourcesbycountry`
    WHERE CountryName = 'Argentina'
  )
ORDER BY seen_at, url
"""


def date_chunks(
    start: date, end: date, days: int = CHUNK_DAYS
) -> list[tuple[date, date]]:
    """Split start..end (both inclusive) into consecutive chunks of up to `days` days."""
    if days < 1:
        raise ValueError("days must be at least 1")
    chunks = []
    while start <= end:
        chunk_end = min(start + timedelta(days=days - 1), end)
        chunks.append((start, chunk_end))
        start = chunk_end + timedelta(days=1)
    return chunks


def job_config(start: date, end: date, **options) -> bigquery.QueryJobConfig:
    """Build the query configuration with the @start and @end parameters."""
    return bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ScalarQueryParameter("start", "DATE", start),
            bigquery.ScalarQueryParameter("end", "DATE", end),
        ],
        **options,
    )


def estimate_gb(client: bigquery.Client, start: date, end: date) -> float:
    """Return how many GB a chunk would process, without running the query."""
    config = job_config(start, end, dry_run=True, use_query_cache=False)
    return client.query(QUERY, job_config=config).total_bytes_processed / 10**9


def fetch_chunk(client: bigquery.Client, start: date, end: date) -> pd.DataFrame:
    """Download the news seen between start and end, both inclusive."""
    config = job_config(start, end, maximum_bytes_billed=MAX_BYTES_PER_CHUNK)
    rows = client.query(QUERY, job_config=config).result()
    return rows.to_dataframe(create_bqstorage_client=False)


def chunk_path(start: date, end: date) -> Path:
    """Return the CSV path for a chunk."""
    return RAW_DIR / f"news_{start}_{end}.csv"


def save_csv(df: pd.DataFrame, path: Path) -> None:
    """Write to a temporary file first, so an interrupted run leaves no partial CSV."""
    tmp = path.with_suffix(".tmp")
    df.to_csv(tmp, index=False)
    tmp.replace(path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download GDELT news in chunks.")
    parser.add_argument("--start", type=date.fromisoformat, default=date(2026, 11, 6))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2026, 12, 11))
    parser.add_argument(
        "--download", action="store_true", help="download, not just estimate"
    )
    args = parser.parse_args()
    if args.start > args.end:
        parser.error("--start must not be after --end")
    # An unfinished day would be saved incomplete and then skipped forever.
    if args.end >= datetime.now(UTC).date():
        parser.error("--end must be before today (UTC)")
    return args


def main() -> None:
    args = parse_args()
    chunks = date_chunks(args.start, args.end)
    pending = [chunk for chunk in chunks if not chunk_path(*chunk).exists()]
    print(f"{len(chunks)} chunks, {len(chunks) - len(pending)} already downloaded")
    if not pending:
        return

    client = bigquery.Client(project=os.environ["BQ_PROJECT"])
    gb = estimate_gb(client, *pending[0])
    print(f"Estimate: {gb:.2f} GB x {len(pending)} chunks = {gb * len(pending):.2f} GB")
    if not args.download:
        print("Nothing downloaded. Add --download to fetch the pending chunks.")
        return

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for start, end in pending:
        df = fetch_chunk(client, start, end)
        if df.empty:
            print(f"{start} to {end}: no rows, file not written")
            continue
        save_csv(df, chunk_path(start, end))
        print(f"{start} to {end}: {len(df)} rows")


if __name__ == "__main__":
    main()
