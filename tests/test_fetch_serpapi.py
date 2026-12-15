from datetime import datetime

import pytest

from trends_vs_news_ar import fetch_serpapi
from trends_vs_news_ar.fetch_serpapi import HOURS_OPTIONS, parse_args


def test_hours_defaults_to_24():
    assert parse_args([]).hours == 24


@pytest.mark.parametrize("hours", HOURS_OPTIONS)
def test_hours_accepts_the_values_serpapi_allows(hours):
    assert parse_args(["--hours", str(hours)]).hours == hours


def test_hours_rejects_any_other_value(capsys):
    with pytest.raises(SystemExit):
        parse_args(["--hours", "12"])

    assert "invalid choice" in capsys.readouterr().err


class FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 15, 10, 0, tzinfo=tz)


class FakeResponse:
    text = '{"trending_searches": [{"query": "duki"}]}'

    def json(self):
        return {"trending_searches": [{"query": "duki"}]}


def test_daily_and_catch_up_files_coexist(monkeypatch, tmp_path):
    # Fixed date, so the test does not depend on the day it runs.
    monkeypatch.setattr(fetch_serpapi, "datetime", FixedDatetime)
    monkeypatch.setattr(fetch_serpapi, "RAW_DIR", tmp_path)
    monkeypatch.setattr(fetch_serpapi, "fetch_trending", lambda *args: FakeResponse())
    monkeypatch.setenv("SERPAPI_KEY", "fake")
    daily = tmp_path / "serpapi" / "2026-12-15.json"
    daily.parent.mkdir()
    daily.write_text("daily run")

    monkeypatch.setattr("sys.argv", ["x", "--hours", "168"])
    fetch_serpapi.main()

    assert daily.read_text() == "daily run"
    assert (tmp_path / "serpapi" / "2026-12-15_168h.json").exists()
