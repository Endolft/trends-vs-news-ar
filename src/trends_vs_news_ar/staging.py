"""Cleaning steps for each source. They take a DataFrame and return a new one."""

import html

import pandas as pd

# GDELT and SerpApi times are in UTC; days are counted in Argentine time.
TIMEZONE = "America/Argentina/Buenos_Aires"


def clean_news(df: pd.DataFrame) -> pd.DataFrame:
    """Decode the titles and turn seen_at into a local date and time."""
    seen_at = pd.to_datetime(df["seen_at"].astype(str), format="%Y%m%d%H%M%S", utc=True)
    seen_at = seen_at.dt.tz_convert(TIMEZONE)
    return df.assign(
        title=df["title"].map(html.unescape, na_action="ignore"),
        seen_at=seen_at,
        date=seen_at.dt.date,
    )


def clean_trends(df: pd.DataFrame) -> pd.DataFrame:
    """Turn refresh_date into a date."""
    return df.assign(refresh_date=pd.to_datetime(df["refresh_date"]).dt.date)


def clean_serpapi(df: pd.DataFrame) -> pd.DataFrame:
    """Keep the useful columns and turn the timestamps into local dates and times.

    end_timestamp is empty for trends that were still active when downloaded.
    """
    df = df[
        [
            "query",
            "start_timestamp",
            "end_timestamp",
            "active",
            "search_volume",
            "increase_percentage",
        ]
    ]
    start = pd.to_datetime(df["start_timestamp"], unit="s", utc=True)
    start = start.dt.tz_convert(TIMEZONE)
    end = pd.to_datetime(df["end_timestamp"], unit="s", utc=True)
    end = end.dt.tz_convert(TIMEZONE)
    df = df.assign(start=start, end=end, date=start.dt.date)
    return df.drop(columns=["start_timestamp", "end_timestamp"])
