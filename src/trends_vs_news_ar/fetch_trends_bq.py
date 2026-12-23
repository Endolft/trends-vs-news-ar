"""Download the daily top Google Trends terms for Argentina from BigQuery.

Run:  uv run --env-file .env python -m trends_vs_news_ar.fetch_trends_bq --start 2026-12-12
"""

from datetime import date, timedelta

import pandas as pd

from trends_vs_news_ar.bq import make_client, parse_args, run_query
from trends_vs_news_ar.paths import RAW_DIR
from trends_vs_news_ar.storage import save_csv

MAX_GB = 20
# The previous day was already in BigQuery at 00:43 (14 Dec), so the default is yesterday.
LAG_DAYS = 1

# The table repeats each term once per region and week, so it is grouped by day.
QUERY = """
SELECT
  refresh_date,
  term,
  MIN(rank) AS mejor_puesto,
  COUNT(DISTINCT region_code) AS regiones
FROM `bigquery-public-data.google_trends.international_top_terms`
WHERE refresh_date BETWEEN @start AND @end
  AND country_code = 'AR'
GROUP BY refresh_date, term
ORDER BY refresh_date, mejor_puesto, term
"""


def missing_days(df: pd.DataFrame, start: date, end: date) -> list[date]:
    """Return the days between start and end, both inclusive, that have no rows."""
    days = (start + timedelta(days=i) for i in range((end - start).days + 1))
    present = set(df["refresh_date"])
    return [day for day in days if day not in present]


def main() -> None:
    """Download the top terms of the range, saving nothing if a day is missing."""
    args = parse_args("Download Google Trends top terms.", lag_days=LAG_DAYS)
    path = RAW_DIR / f"trends_{args.start}_{args.end}.csv"
    if path.exists():
        print(f"{path.name} already downloaded")
        return

    client = make_client()
    df = run_query(client, QUERY, args.start, args.end, MAX_GB)
    # A saved file is never downloaded again, so an incomplete one must not be saved.
    if missing := missing_days(df, args.start, args.end):
        days = ", ".join(str(day) for day in missing)
        raise SystemExit(f"File not written, no data for: {days}")
    save_csv(df, path)
    print(f"{path.name}: {len(df)} rows")


if __name__ == "__main__":
    main()
