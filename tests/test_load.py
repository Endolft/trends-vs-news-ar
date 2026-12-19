from datetime import date, datetime

import pytest
from helpers import FakeConnection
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


def test_load_takes_a_day_or_a_range():
    assert load.parse_args(["--day", "2026-12-16"]) == ([date(2026, 12, 16)], True)
    assert load.parse_args(["--from", "2026-12-15", "--to", "2026-12-16"]) == (
        [date(2026, 12, 15), date(2026, 12, 16)],
        False,
    )


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--day", "2026-12-16", "--from", "2026-12-15", "--to", "2026-12-16"],
        ["--from", "2026-12-16", "--to", "2026-12-15"],
        ["--from", "2026-12-16"],
    ],
)
def test_load_rejects_other_combinations(argv):
    with pytest.raises(SystemExit):
        load.parse_args(argv)


def test_a_range_prints_the_days_without_staging_files(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(transform, "STAGING_DIR", tmp_path)
    for source in load.SILVER:
        transform.day_path(source, date(2026, 12, 15)).parent.mkdir(parents=True)
        transform.day_path(source, date(2026, 12, 15)).touch()
    # Only the skipped-days message is tested: reading and inserting are faked.
    monkeypatch.setattr(load.pd, "read_parquet", lambda path: None)
    monkeypatch.setattr(load, "to_silver", lambda source, df: None)
    monkeypatch.setattr(load, "records", lambda df: [("row",)])
    monkeypatch.setattr(load, "insert", lambda cur, schema, table, rows: None)
    monkeypatch.setattr(load, "connect", FakeConnection)
    monkeypatch.setenv("REDSHIFT_SCHEMA", "s")

    load.main(["--from", "2026-12-15", "--to", "2026-12-16"])

    assert "Skipped, no staging files: 2026-12-16" in capsys.readouterr().out
