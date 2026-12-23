"""Cleaning steps for each source. They take a DataFrame and return a new one."""

import html
from datetime import date, timedelta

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
    """Turn refresh_date from text into a date."""
    return df.assign(refresh_date=pd.to_datetime(df["refresh_date"]).dt.date)


def covered_days(downloaded_at: pd.Timestamp, hours: int) -> list[date]:
    """Argentine days that ended inside the download window.

    The daily run (24 hours at 00:00) covers only the day that just ended.
    """
    first = (downloaded_at - pd.Timedelta(hours=hours)).tz_convert(TIMEZONE).date()
    last = downloaded_at.tz_convert(TIMEZONE).date() - timedelta(days=1)
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def assign_days(download: pd.DataFrame) -> pd.DataFrame:
    """Repeat each trend of a download once per covered day it was alive on.

    Alive means it started before the day ended and had not ended before it began.
    """
    if download.empty:  # a download with no trends has no time to read below
        return download
    days = covered_days(download["downloaded_at"].iloc[0], download["hours"].iloc[0])
    # explode repeats the index, so it is reset to keep the filter below aligned.
    df = download.assign(date=[days] * len(download)).explode("date")
    df = df.dropna(subset=["date"]).reset_index(drop=True)
    start = pd.to_datetime(df["start_timestamp"], unit="s", utc=True)
    end = pd.to_datetime(df["end_timestamp"], unit="s", utc=True)
    day_start = pd.to_datetime(df["date"]).dt.tz_localize(TIMEZONE)
    day_end = day_start + pd.Timedelta(days=1)
    return df[(start < day_end) & (end.isna() | (end >= day_start))]


def clean_serpapi(df: pd.DataFrame) -> pd.DataFrame:
    """Keep the useful columns, with local times, the UTC start and the duration.

    Rows come already assigned to their day by assign_days; none is dropped here.
    end and duration_minutes are empty for trends still active when downloaded.
    """
    df = df[
        [
            "date",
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
    start = start_utc.dt.tz_convert(TIMEZONE)
    df = df.assign(
        categories=df["categories"].map(lambda cats: [cat["name"] for cat in cats]),
        start=start,
        start_utc=start_utc,
        end=end_utc.dt.tz_convert(TIMEZONE),
        duration_minutes=((end_utc - start_utc).dt.total_seconds() // 60).astype(
            "Int64"
        ),
        start_date=start.dt.date,
    )
    return df.drop(columns=["start_timestamp", "end_timestamp"])
