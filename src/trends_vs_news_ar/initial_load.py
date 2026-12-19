import json

import pandas as pd

from trends_vs_news_ar.paths import COMBINED_DIR, RAW_DIR
from trends_vs_news_ar.schemas import NEWS_RAW, TRENDS_RAW, SerpApiResponse, check
from trends_vs_news_ar.staging import TIMEZONE, assign_days
from trends_vs_news_ar.storage import save_csv, save_parquet


def combine(
    frames: list[pd.DataFrame], key: list[str], sort_by: list[str]
) -> pd.DataFrame:
    """Concatenate the frames, drop duplicates on key and sort."""
    df = pd.concat(frames, axis=0, ignore_index=True)
    # The first row is kept: callers pass the frames in priority order. For SerpApi
    # that is the newest download first (see load_serpapi).
    df = df.drop_duplicates(subset=key, keep="first")
    df = df.sort_values(by=sort_by, ascending=False)
    return df


def load_csvs(pattern: str, schema: dict[str, str]) -> list[pd.DataFrame]:
    """Read every csv in data/raw that matches the pattern, with the schema's types."""
    frames = []
    for csv in RAW_DIR.glob(pattern):
        df = pd.read_csv(csv, dtype=schema)
        check(df, schema, csv.name)
        frames.append(df)
    return frames


def serpapi_frame(data: SerpApiResponse) -> pd.DataFrame:
    """The trends of one SerpApi download, with when it was made and its window."""
    downloaded_at = pd.Timestamp(data["search_metadata"]["created_at"])
    df = pd.DataFrame(data["trending_searches"])
    df["downloaded_at"] = downloaded_at
    df["snapshot_date"] = downloaded_at.tz_convert(TIMEZONE).date()
    df["hours"] = data["search_parameters"]["hours"]
    return df


def newest_first(frames: list[pd.DataFrame]) -> list[pd.DataFrame]:
    """SerpApi downloads sorted by the time in the JSON, newest first.

    File names do not follow download order: 2026-12-12_48h.json is the older one.
    """
    return sorted(frames, key=lambda df: df["downloaded_at"].iloc[0], reverse=True)


def load_serpapi() -> list[pd.DataFrame]:
    """Read every SerpApi JSON in data/raw as it comes, newest download first."""
    return newest_first(
        [
            serpapi_frame(json.loads(path.read_text(encoding="utf-8")))
            for path in RAW_DIR.glob("serpapi/*.json")
        ]
    )


def serpapi_by_day(downloads: list[pd.DataFrame]) -> pd.DataFrame:
    """Rows of every download, assigned to the days each trend was alive on.

    The downloads come newest first, so combine keeps the newest for each day.
    """
    return combine(
        [assign_days(download) for download in downloads],
        key=["date", "query", "start_timestamp"],
        sort_by=["date", "start_timestamp"],
    )


def print_summary(name: str, rows_in: int, rows_out: int) -> None:
    print(f"{name}: {rows_in} read, {rows_out} kept, {rows_in - rows_out} duplicates")


def main() -> None:
    # --- Trends ---
    trends_frames = load_csvs("trends_*.csv", TRENDS_RAW)
    trends = combine(
        trends_frames, key=["refresh_date", "term"], sort_by=["refresh_date", "term"]
    )
    save_csv(trends, COMBINED_DIR / "trends.csv")

    # --- News ---
    news_frames = load_csvs("news_*.csv", NEWS_RAW)
    news = combine(news_frames, key=["url"], sort_by=["seen_at", "title"])
    save_csv(news, COMBINED_DIR / "news.csv")

    # --- SerpApi ---
    # Each day's download is a snapshot and is kept whole. Within the same day, the
    # newest download comes first, so combine keeps it.
    serpapi_frames = load_serpapi()
    serpapi = combine(
        serpapi_frames,
        key=["snapshot_date", "query", "start_timestamp"],
        sort_by=["snapshot_date", "start_timestamp"],
    )
    # Parquet keeps the nested fields (categories, trend_breakdown) as lists.
    # This file, one snapshot per download day, stays until the per-day files below
    # are approved.
    save_parquet(serpapi, COMBINED_DIR / "serpapi.parquet")

    # --- SerpApi, one file per day the trends were alive ---
    # Same function for the history and for the daily run.
    serpapi_days = serpapi_by_day(serpapi_frames)
    for day, rows in serpapi_days.groupby("date"):
        save_parquet(rows, COMBINED_DIR / "serpapi" / f"date={day}.parquet")

    print_summary("Trends", sum(len(df) for df in trends_frames), len(trends))
    print_summary("News", sum(len(df) for df in news_frames), len(news))
    print_summary("SerpApi", sum(len(df) for df in serpapi_frames), len(serpapi))
    print(f"SerpApi by day: {serpapi_days['date'].nunique()} days")
    print("Initial load completed successfully.")


if __name__ == "__main__":
    main()
