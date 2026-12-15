from datetime import date

import pandas as pd

from trends_vs_news_ar.schemas import NEWS, SERPAPI, TRENDS, check
from trends_vs_news_ar.staging import clean_news, clean_serpapi, clean_trends


def make_news(seen_at: int, title: str | None) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "seen_at": [seen_at],
            "outlet": ["tn.com.ar"],
            "title": pd.Series([title], dtype="str"),
            "url": ["https://tn.com.ar/nota"],
        }
    )


def make_serpapi(end_timestamp: int | None) -> pd.DataFrame:
    """One trend that started on 7 Dec 2026 at 02:00 UTC (23:00 of the 6th in Argentina)."""
    return pd.DataFrame(
        {
            "snapshot_date": [date(2026, 12, 7)],
            "query": ["duki"],
            "start_timestamp": [1796608800],
            "end_timestamp": [end_timestamp],
            "active": [end_timestamp is None],
            "search_volume": [20000],
            "increase_percentage": [1000],
            "categories": [[{"id": 17, "name": "Sports"}, {"id": 4, "name": "Music"}]],
            "trend_breakdown": [["duki entradas"]],
        }
    )


# 01:30 UTC is still the previous day in Argentina (UTC-3).
def test_clean_news_counts_the_day_in_argentine_time():
    news = clean_news(make_news(20261107013000, "Nota"))

    assert news["date"].iloc[0] == date(2026, 11, 6)
    assert str(news["seen_at"].iloc[0]) == "2026-11-06 22:30:00-03:00"
    assert str(news["seen_at_utc"].iloc[0]) == "2026-11-07 01:30:00+00:00"


def test_clean_news_decodes_the_titles():
    news = clean_news(make_news(20261107013000, "Juli&#xE1;n &#xC1;lvarez"))

    assert news["title"].iloc[0] == "Julián Álvarez"


def test_clean_news_drops_the_incomplete_first_day():
    news = clean_news(make_news(20261106013000, "Nota"))

    assert news.empty


def test_clean_news_drops_news_without_a_title():
    news = clean_news(make_news(20261107013000, None))

    assert news.empty


def test_clean_serpapi_measures_the_duration_of_a_finished_trend():
    trends = clean_serpapi(make_serpapi(end_timestamp=1796608800 + 90 * 60))

    assert trends["duration_minutes"].iloc[0] == 90
    assert trends["date"].iloc[0] == date(2026, 12, 6)


def test_clean_serpapi_leaves_the_end_empty_for_an_active_trend():
    trends = clean_serpapi(make_serpapi(end_timestamp=None))

    assert trends["end"].isna().all()
    assert trends["duration_minutes"].isna().all()


def test_clean_serpapi_keeps_only_the_category_names():
    trends = clean_serpapi(make_serpapi(end_timestamp=None))

    assert trends["categories"].iloc[0] == ["Sports", "Music"]


# check() would stop the pipeline if a function and its schema drift apart.
def test_each_cleaning_function_returns_its_schema():
    trends = pd.DataFrame(
        {
            "refresh_date": ["2026-12-07"],
            "term": pd.Series(["duki"], dtype="str"),
            "mejor_puesto": [1],
            "regiones": [24],
        }
    )

    check(clean_news(make_news(20261107013000, "Nota")), NEWS, "news")
    check(clean_trends(trends), TRENDS, "trends")
    check(clean_serpapi(make_serpapi(end_timestamp=None)), SERPAPI, "serpapi")
