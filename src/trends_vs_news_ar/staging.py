"""Cleaning steps for each source. They take a DataFrame and return a new one."""

import html

import pandas as pd

# GDELT and SerpApi times are in UTC; days are counted in Argentine time.
TIMEZONE = "America/Argentina/Buenos_Aires"


def clean_news(df: pd.DataFrame) -> pd.DataFrame:
    """Decode the titles and add the local date and time, keeping the UTC time."""
    seen_at_utc = pd.to_datetime(
        df["seen_at"].astype(str), format="%Y%m%d%H%M%S", utc=True
    )
    seen_at = seen_at_utc.dt.tz_convert(TIMEZONE)
    return df.assign(
        title=df["title"].map(html.unescape, na_action="ignore"),
        seen_at=seen_at,
        seen_at_utc=seen_at_utc,
        date=seen_at.dt.date,
    )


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
    start_utc = pd.to_datetime(df["start_timestamp"], unit="s", utc=True)
    end_utc = pd.to_datetime(df["end_timestamp"], unit="s", utc=True)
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
