import pytest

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
