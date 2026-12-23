"""Types of the data the project works with.

- The SerpApi JSON, as TypedDicts: they document its fields for the editor and type
  checkers, but are not checked when the program runs.
- Each table, as {column: pandas type}: check() verifies them when the program runs.
"""

from typing import NotRequired, TypedDict

import pandas as pd

from trends_vs_news_ar.staging import TIMEZONE

# --- SerpApi JSON (data/raw/serpapi) ---


class Category(TypedDict):
    """A SerpApi trend category."""

    id: int
    name: str


class TrendingSearch(TypedDict):
    """One trend of a SerpApi "Trending Now" response."""

    query: str
    start_timestamp: int  # seconds since 1970, UTC
    end_timestamp: NotRequired[int]  # missing while the trend is still active
    active: bool
    search_volume: int
    increase_percentage: int
    categories: list[Category]
    trend_breakdown: NotRequired[list[str]]  # related searches, when Google groups them
    serpapi_google_trends_link: str
    news_page_token: str
    serpapi_news_link: str


class SearchMetadata(TypedDict):
    """Metadata of a SerpApi download."""

    status: str
    created_at: str  # download time, as "2026-12-12 23:04:50 UTC"


class SearchParameters(TypedDict):
    """Parameters of a SerpApi request, as echoed in the response."""

    hours: int  # window of the request, counted back from created_at


class SerpApiResponse(TypedDict):
    """The fields of a SerpApi "Trending Now" JSON that the project reads."""

    search_metadata: SearchMetadata
    search_parameters: SearchParameters
    trending_searches: list[TrendingSearch]


LOCAL_TIME = f"datetime64[us, {TIMEZONE}]"
UTC_TIME = "datetime64[us, UTC]"
# Days without a time are Python dates, which pandas stores as "object". check() only
# sees "object", so it would not notice a text in its place.
DAY = "object"

# --- CSV tables, as downloaded (data/raw) and read back from the raw tables ---

NEWS_RAW = {
    "seen_at": "int64",  # UTC, written as 20261128234500
    "outlet": "str",
    "title": "str",
    "url": "str",
}

TRENDS_RAW = {
    "refresh_date": "str",
    "term": "str",
    "mejor_puesto": "int64",
    "regiones": "int64",
}

# --- Cleaned (data/staging) ---

NEWS = {
    "seen_at": LOCAL_TIME,
    "outlet": "str",
    "title": "str",
    "url": "str",
    "seen_at_utc": UTC_TIME,
    "date": DAY,
}

TRENDS = {
    "refresh_date": DAY,
    "term": "str",
    "mejor_puesto": "int64",
    "regiones": "int64",
}

SERPAPI = {
    "date": DAY,  # an Argentine day the trend was alive on; one row per day
    "query": "str",
    "active": "bool",
    "search_volume": "int64",
    "increase_percentage": "int64",
    "categories": "object",  # list of category names
    "start": LOCAL_TIME,
    "start_utc": UTC_TIME,
    "end": LOCAL_TIME,  # empty while the trend is still active
    "duration_minutes": "Int64",  # nullable, like end
    "start_date": DAY,
}


def check(df: pd.DataFrame, schema: dict[str, str], name: str) -> None:
    """Fail if the table does not have exactly the columns and types of the schema.

    The order of the columns does not matter: pandas uses their names.
    """
    missing = set(schema) - set(df.columns)
    extra = set(df.columns) - set(schema)
    if missing or extra:
        raise ValueError(
            f"{name}: missing columns {sorted(missing)}, unexpected {sorted(extra)}"
        )
    wrong = {
        column: str(df[column].dtype)
        for column, expected in schema.items()
        if str(df[column].dtype) != expected
    }
    if wrong:
        raise ValueError(f"{name}: wrong types {wrong}")
