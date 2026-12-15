"""Cleaning steps for each source. They take a DataFrame and return a new one."""

import html
from datetime import date

import pandas as pd

# GDELT and SerpApi times are in UTC; days are counted in Argentine time.
TIMEZONE = "America/Argentina/Buenos_Aires"
# First complete Argentine day. The history starts at 00:00 UTC of 6 Nov, so the
# earlier news (21:00 to 24:00 of 5 Nov in Argentina) are an incomplete day.
FIRST_DAY = date(2026, 11, 6)


def clean_news(df: pd.DataFrame) -> pd.DataFrame:
    """Decode the titles and add the local date and time, keeping the UTC time.

    Drops news without a title, which cannot be matched with a trend, and news from
    before FIRST_DAY.
    """
    df = df.dropna(subset=["title"])
    seen_at_utc = pd.to_datetime(
        df["seen_at"].astype(str), format="%Y%m%d%H%M%S", utc=True
    )
    seen_at = seen_at_utc.dt.tz_convert(TIMEZONE)
    df = df.assign(
        title=df["title"].map(html.unescape),
        seen_at=seen_at,
        seen_at_utc=seen_at_utc,
        date=seen_at.dt.date,
    )
    return df[df["date"] >= FIRST_DAY]


def clean_trends(df: pd.DataFrame) -> pd.DataFrame:
    """Turn refresh_date into a date."""
    return df.assign(refresh_date=pd.to_datetime(df["refresh_date"]).dt.date)


def clean_serpapi(df: pd.DataFrame) -> pd.DataFrame:
    """Keep the useful columns, with local times, the UTC start and the duration.

    end and duration_minutes are empty for trends still active when downloaded.
    """
    df = df[
        [
            "snapshot_date",
            "query",
            "start_timestamp",
            "end_timestamp",
            "active",
            "search_volume",
            "increase_percentage",
            "categories",
        ]
    ]
    # as_unit fixes the precision: an all-empty column would come out in seconds.
    start_utc = pd.to_datetime(df["start_timestamp"], unit="s", utc=True).dt.as_unit(
        "us"
    )
    end_utc = pd.to_datetime(df["end_timestamp"], unit="s", utc=True).dt.as_unit("us")
    minutes = (end_utc - start_utc).dt.total_seconds() // 60
    start = start_utc.dt.tz_convert(TIMEZONE)
    df = df.assign(
        categories=df["categories"].map(lambda cats: [cat["name"] for cat in cats]),
        start=start,
        start_utc=start_utc,
        end=end_utc.dt.tz_convert(TIMEZONE),
        duration_minutes=minutes.astype("Int64"),
        date=start.dt.date,
    )
    return df.drop(columns=["start_timestamp", "end_timestamp"])
