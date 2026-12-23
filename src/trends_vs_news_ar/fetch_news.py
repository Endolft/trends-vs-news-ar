"""Download Argentine news from GDELT (BigQuery) in small date chunks.

A month-long CSV downloaded from the BigQuery console was missing rows, apparently
truncated by its size limit. Each chunk is fetched through the API instead and
saved to its own file in data/raw.

Days are Argentine days. By default it goes up to yesterday, so it can run after 00:00.

Run:  uv run --env-file .env python -m trends_vs_news_ar.fetch_news --start 2026-11-06
"""

from datetime import date, timedelta
from pathlib import Path

from trends_vs_news_ar.bq import make_client, parse_args, run_query
from trends_vs_news_ar.paths import RAW_DIR
from trends_vs_news_ar.storage import save_csv

CHUNK_DAYS = 5
MAX_GB_PER_CHUNK = 6

# @start and @end are Argentine days, both inclusive. Partitions are UTC days, so one
# more is read: an Argentine day ends at 03:00 UTC of the next one.
QUERY = """
SELECT
  DATE AS seen_at,
  SourceCommonName AS outlet,
  REGEXP_EXTRACT(Extras, r'<PAGE_TITLE>(.*?)</PAGE_TITLE>') AS title,
  DocumentIdentifier AS url
FROM `gdelt-bq.gdeltv2.gkg_partitioned`
WHERE _PARTITIONTIME >= TIMESTAMP(@start)
  AND _PARTITIONTIME < TIMESTAMP(DATE_ADD(@end, INTERVAL 2 DAY))
  AND DATE(
    PARSE_TIMESTAMP('%Y%m%d%H%M%S', CAST(DATE AS STRING)),
    'America/Argentina/Buenos_Aires'
  ) BETWEEN @start AND @end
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


def chunk_path(start: date, end: date) -> Path:
    """Return the CSV path of the chunk from start to end."""
    return RAW_DIR / f"news_{start}_{end}.csv"


def main() -> None:
    """Download the news chunks not downloaded yet, up to yesterday by default."""
    args = parse_args("Download GDELT news in chunks.", lag_days=1)
    chunks = date_chunks(args.start, args.end)
    pending = [chunk for chunk in chunks if not chunk_path(*chunk).exists()]
    print(f"{len(chunks)} chunks, {len(chunks) - len(pending)} already downloaded")
    if not pending:
        return

    client = make_client()
    for start, end in pending:
        df = run_query(client, QUERY, start, end, MAX_GB_PER_CHUNK)
        if df.empty:
            print(f"{start} to {end}: no rows, file not written")
            continue
        save_csv(df, chunk_path(start, end))
        print(f"{start} to {end}: {len(df)} rows")


if __name__ == "__main__":
    main()
