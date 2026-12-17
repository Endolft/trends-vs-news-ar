from datetime import date, datetime

import pytest
from test_staging import make_serpapi

from trends_vs_news_ar import load, transform
from trends_vs_news_ar.load import records, to_silver
from trends_vs_news_ar.staging import assign_days, clean_serpapi
from trends_vs_news_ar.warehouse import TABLES


def silver_serpapi(**trend) -> list[tuple]:
    df = to_silver("serpapi", clean_serpapi(assign_days(make_serpapi(**trend))))
    return records(df)


def test_serpapi_rows_have_utc_times_and_categories_as_json():
    row = silver_serpapi(start="2026-12-09 10:00", end="2026-12-09 12:30")[0]
    values = dict(zip(TABLES["silver_serpapi_trends"], row))

    assert values["start_utc"] == datetime(2026, 12, 9, 13, 0)
    assert values["end_utc"] == datetime(2026, 12, 9, 15, 30)
    assert values["duration_minutes"] == 150
    assert values["categories"] == '["Sports", "Music"]'
    assert values["date"] == date(2026, 12, 9)


def test_an_active_trend_has_no_end_and_no_duration():
    row = silver_serpapi(start="2026-12-09 10:00")[0]
    values = dict(zip(TABLES["silver_serpapi_trends"], row))

    assert values["end_utc"] is None
    assert values["duration_minutes"] is None


# psycopg2 cannot send numpy numbers, so every value must be a plain Python one.
def test_records_only_hold_python_types():
    row = silver_serpapi(start="2026-12-09 10:00")[0]

    allowed = (str, int, bool, date, datetime, type(None))
    assert all(type(value) in allowed for value in row)


# The check happens before connecting, so no credentials are needed here.
def test_a_missing_day_fails_before_connecting(monkeypatch, tmp_path):
    monkeypatch.setattr(transform, "STAGING_DIR", tmp_path)
    monkeypatch.setattr(load, "connect", lambda: pytest.fail("should not connect"))

    with pytest.raises(SystemExit, match="Missing staging files"):
        load.main(["--day", "2026-12-16"])
