"""Steps shared by the staging: joining tables from several files and SerpApi downloads."""

import pandas as pd

from trends_vs_news_ar.schemas import SerpApiResponse
from trends_vs_news_ar.staging import assign_days


def combine(
    frames: list[pd.DataFrame], key: list[str], sort_by: list[str]
) -> pd.DataFrame:
    """Concatenate the frames, keep the first row per key and sort descending."""
    df = pd.concat(frames, axis=0, ignore_index=True)
    # The first row is kept: callers pass the frames in priority order. For SerpApi
    # that is the newest download first (see newest_first).
    df = df.drop_duplicates(subset=key, keep="first")
    df = df.sort_values(by=sort_by, ascending=False)
    return df


def serpapi_frame(data: SerpApiResponse) -> pd.DataFrame:
    """Return the trends of one SerpApi download, with its time and window."""
    df = pd.DataFrame(data["trending_searches"])
    df["downloaded_at"] = pd.Timestamp(data["search_metadata"]["created_at"])
    df["hours"] = data["search_parameters"]["hours"]
    return df


def newest_first(frames: list[pd.DataFrame]) -> list[pd.DataFrame]:
    """SerpApi downloads sorted by the time in the JSON, newest first.

    File names do not follow download order: 2026-12-12_48h.json is the older one.
    """
    return sorted(frames, key=lambda df: df["downloaded_at"].iloc[0], reverse=True)


def serpapi_by_day(downloads: list[pd.DataFrame]) -> pd.DataFrame:
    """Rows of every download, assigned to the days each trend was alive on.

    The downloads come newest first, so combine keeps the newest for each day.
    """
    return combine(
        [assign_days(download) for download in downloads],
        key=["date", "query", "start_timestamp"],
        sort_by=["date", "start_timestamp"],
    )
