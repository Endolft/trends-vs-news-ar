"""Download the daily top Google Trends terms for Argentina from BigQuery.

Run:  uv run --env-file .env python -m trends_vs_news_ar.fetch_trends_bq
"""

from trends_vs_news_ar.bq import make_client, parse_args, run_query
from trends_vs_news_ar.paths import RAW_DIR
from trends_vs_news_ar.storage import save_csv

MAX_GB = 20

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


def main() -> None:
    args = parse_args("Download Google Trends top terms.")
    path = RAW_DIR / f"trends_{args.start}_{args.end}.csv"
    if path.exists():
        print(f"{path.name} already downloaded")
        return

    client = make_client()
    df = run_query(client, QUERY, args.start, args.end, MAX_GB)
    if df.empty:
        print("No rows, file not written")
        return
    save_csv(df, path)
    days = (args.end - args.start).days + 1
    print(f"{path.name}: {len(df)} rows, {df['refresh_date'].nunique()} of {days} days")


if __name__ == "__main__":
    main()
