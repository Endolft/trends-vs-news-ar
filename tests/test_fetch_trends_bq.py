"""Tests for the missing-days check. BigQuery is replaced, so no query is run."""

from datetime import date

import pandas as pd
import pytest

from trends_vs_news_ar import fetch_trends_bq

START = date(2026, 11, 6)
MIDDLE = date(2026, 11, 7)
END = date(2026, 11, 8)
FILE_NAME = "trends_2026-11-06_2026-11-08.csv"


def make_trends(*days: date) -> pd.DataFrame:
    return pd.DataFrame({"refresh_date": days, "term": "duki"})


@pytest.fixture
def run_main(monkeypatch, tmp_path):
    """Run main() with a fake BigQuery answer, saving into a temporary folder."""

    def run(answer: pd.DataFrame) -> None:
        monkeypatch.setattr(fetch_trends_bq, "RAW_DIR", tmp_path)
        monkeypatch.setattr(fetch_trends_bq, "make_client", lambda: None)
        monkeypatch.setattr(fetch_trends_bq, "run_query", lambda *args: answer)
        monkeypatch.setattr("sys.argv", ["x", "--start", str(START), "--end", str(END)])
        fetch_trends_bq.main()

    return run


def test_missing_days_is_empty_when_every_day_is_present():
    df = make_trends(START, MIDDLE, END)

    assert fetch_trends_bq.missing_days(df, START, END) == []


def test_missing_days_returns_the_absent_day():
    df = make_trends(START, END)

    assert fetch_trends_bq.missing_days(df, START, END) == [MIDDLE]


def test_main_saves_the_file_when_every_day_is_present(run_main, tmp_path):
    run_main(make_trends(START, MIDDLE, END))

    assert len(pd.read_csv(tmp_path / FILE_NAME)) == 3


# A saved file is never downloaded again, so saving it would lose the missing day.
def test_main_fails_and_saves_nothing_when_a_day_is_missing(run_main, tmp_path):
    with pytest.raises(SystemExit, match="2026-11-07"):
        run_main(make_trends(START, END))

    assert list(tmp_path.iterdir()) == []
