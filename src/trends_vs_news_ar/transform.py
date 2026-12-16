"""Clean the combined data and save one Parquet file per source in data/staging.

Run after initial_load:  uv run python -m trends_vs_news_ar.transform
"""

import pandas as pd

from trends_vs_news_ar.initial_load import load_serpapi
from trends_vs_news_ar.paths import COMBINED_DIR, STAGING_DIR
from trends_vs_news_ar.schemas import (
    NEWS,
    NEWS_RAW,
    SERPAPI,
    TRENDS,
    TRENDS_RAW,
    check,
)
from trends_vs_news_ar.staging import clean_news, clean_serpapi, clean_trends
from trends_vs_news_ar.storage import save_parquet


def main() -> None:
    # --- News ---
    news = clean_news(pd.read_csv(COMBINED_DIR / "news.csv", dtype=NEWS_RAW))
    check(news, NEWS, "news")
    save_parquet(news, STAGING_DIR / "news.parquet")

    # --- Trends (BigQuery) ---
    trends = clean_trends(pd.read_csv(COMBINED_DIR / "trends.csv", dtype=TRENDS_RAW))
    check(trends, TRENDS, "trends")
    save_parquet(trends, STAGING_DIR / "trends.parquet")

    # --- Trends (SerpApi), from the per-day files ---
    days = sorted((COMBINED_DIR / "serpapi").glob("date=*.parquet"))
    serpapi = clean_serpapi(pd.concat(map(pd.read_parquet, days), ignore_index=True))
    check(serpapi, SERPAPI, "serpapi")
    save_parquet(serpapi, STAGING_DIR / "serpapi.parquet")

    # Trends that fall in no covered day, e.g. ones that ended before the first one.
    raw = pd.concat(load_serpapi()).drop_duplicates(["query", "start_timestamp"])
    kept = serpapi.drop_duplicates(["query", "start"])

    print(f"News: {len(news)} rows")
    print(f"Trends: {len(trends)} rows")
    print(f"SerpApi: {len(serpapi)} rows")
    print(f"SerpApi: {len(raw) - len(kept)} trends from raw in no day")
    print("Transform completed successfully.")


if __name__ == "__main__":
    main()
