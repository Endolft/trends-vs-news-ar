from datetime import date

import pandas as pd

from trends_vs_news_ar.initial_load import serpapi_by_day
from trends_vs_news_ar.schemas import NEWS, SERPAPI, TRENDS, check
from trends_vs_news_ar.staging import (
    TIMEZONE,
    assign_days,
    clean_news,
    clean_serpapi,
    clean_trends,
    covered_days,
)


def make_news(seen_at: int, title: str | None) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "seen_at": [seen_at],
            "outlet": ["tn.com.ar"],
            "title": pd.Series([title], dtype="str"),
            "url": ["https://tn.com.ar/nota"],
        }
    )


def argentine_time(text: str) -> pd.Timestamp:
    return pd.Timestamp(text, tz=TIMEZONE)


def make_serpapi(
    start: str,
    end: str | None = None,
    downloaded_at: str = "2026-12-10 00:00:30",
    hours: int = 24,
    volume: int = 20000,
) -> pd.DataFrame:
    """One trend from one download, as load_serpapi returns it. Times are Argentine."""
    return pd.DataFrame(
        {
            "downloaded_at": [argentine_time(downloaded_at).tz_convert("UTC")],
            "hours": [hours],
            "query": ["duki"],
            "start_timestamp": [int(argentine_time(start).timestamp())],
            "end_timestamp": [int(argentine_time(end).timestamp()) if end else None],
            "active": [end is None],
            "search_volume": [volume],
            "increase_percentage": [1000],
            "categories": [[{"id": 17, "name": "Sports"}, {"id": 4, "name": "Music"}]],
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


# A run a few seconds after midnight still covers the whole day that just ended.
def test_the_daily_run_covers_only_the_day_that_just_ended():
    downloaded_at = argentine_time("2026-12-10 00:00:30")

    assert covered_days(downloaded_at, hours=24) == [date(2026, 12, 9)]


def test_a_catch_up_run_covers_the_seven_previous_days():
    days = covered_days(argentine_time("2026-12-14 00:43"), hours=168)

    assert days[0] == date(2026, 12, 7)
    assert days[-1] == date(2026, 12, 13)


# Monday 7 Dec to Wednesday 9 Dec 2026.
def test_a_trend_counts_on_every_day_it_was_alive():
    download = make_serpapi(
        start="2026-12-07 22:00",
        end="2026-12-09 02:00",
        downloaded_at="2026-12-14 00:43",
        hours=168,
    )

    days = assign_days(download)["date"].tolist()

    assert days == [date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 9)]


def test_a_trend_that_ended_before_the_day_is_left_out():
    download = make_serpapi(start="2026-12-07 10:00", end="2026-12-08 09:00")

    assert assign_days(download).empty


def test_an_active_trend_counts_on_the_day():
    download = make_serpapi(start="2026-12-07 10:00")

    assert assign_days(download)["date"].tolist() == [date(2026, 12, 9)]


def test_a_download_without_trends_gives_no_rows():
    download = make_serpapi(start="2026-12-09 10:00").iloc[:0]

    assert assign_days(download).empty


# The rule uses < for the start and >= for the end; one minute off changes the day.
def test_the_edges_of_the_day():
    ends_at_midnight = make_serpapi(start="2026-12-08 22:00", end="2026-12-09 00:00")
    starts_at_midnight = make_serpapi(start="2026-12-10 00:00")

    assert assign_days(ends_at_midnight)["date"].tolist() == [date(2026, 12, 9)]
    assert assign_days(starts_at_midnight).empty


def test_clean_serpapi_keeps_every_row_and_measures_the_duration():
    rows = assign_days(
        make_serpapi(
            start="2026-12-07 22:00",
            end="2026-12-09 02:00",
            downloaded_at="2026-12-14 00:43",
            hours=168,
        )
    )

    trends = clean_serpapi(rows)

    assert len(trends) == len(rows) == 3
    assert trends["duration_minutes"].tolist() == [28 * 60] * 3
    assert trends["start_date"].tolist() == [date(2026, 12, 7)] * 3
    assert trends["categories"].iloc[0] == ["Sports", "Music"]


def test_clean_serpapi_leaves_the_end_empty_for_an_active_trend():
    trends = clean_serpapi(assign_days(make_serpapi(start="2026-12-07 10:00")))

    assert trends["end"].isna().all()
    assert trends["duration_minutes"].isna().all()


# A late 168-hour run starts on 9 Dec at 20:04, so it only has the end of that day.
# It wins for the trends both runs have, but must not remove the others.
def test_a_partial_download_keeps_the_trends_of_a_complete_one():
    daily = pd.concat(
        [
            make_serpapi(start="2026-12-09 08:00", end="2026-12-09 10:00"),
            make_serpapi(start="2026-12-09 21:00", end="2026-12-10 02:00"),
        ],
        ignore_index=True,
    )
    late = make_serpapi(
        start="2026-12-09 21:00",
        end="2026-12-10 02:00",
        downloaded_at="2026-12-16 20:04",
        hours=168,
        volume=50000,
    )

    complete = serpapi_by_day([daily])
    both = serpapi_by_day([late, daily])
    day = date(2026, 12, 9)

    assert len(both[both["date"] == day]) == len(complete[complete["date"] == day])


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
    serpapi = clean_serpapi(assign_days(make_serpapi(start="2026-12-09 10:00")))

    check(serpapi, SERPAPI, "serpapi")
