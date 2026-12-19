import pandas as pd
import pytest

from trends_vs_news_ar.load import SILVER
from trends_vs_news_ar.schemas import NEWS, SERPAPI, TRENDS, check
from trends_vs_news_ar.warehouse import TABLES

SCHEMA = {"term": "str", "mejor_puesto": "int64"}


def test_check_accepts_a_matching_table():
    df = pd.DataFrame({"term": ["duki"], "mejor_puesto": [1]})

    check(df, SCHEMA, "trends")


def test_check_accepts_columns_in_another_order():
    df = pd.DataFrame({"mejor_puesto": [1], "term": ["duki"]})

    check(df, SCHEMA, "trends")


def test_check_fails_on_a_missing_column():
    df = pd.DataFrame({"term": ["duki"]})

    with pytest.raises(ValueError, match="missing columns"):
        check(df, SCHEMA, "trends")


# A number read as text would compare wrong without any error.
def test_check_fails_on_a_wrong_type():
    df = pd.DataFrame({"term": ["duki"], "mejor_puesto": ["1"]})

    with pytest.raises(ValueError, match="mejor_puesto"):
        check(df, SCHEMA, "trends")


# Silver drops the local times of the staging and adds end_utc; the rest must match.
SILVER_DROPS = {"news": {"seen_at"}, "trends": set(), "serpapi": {"start", "end"}}
SILVER_ADDS = {"news": set(), "trends": set(), "serpapi": {"end_utc"}}


@pytest.mark.parametrize("source", ["news", "trends", "serpapi"])
def test_staging_columns_match_the_silver_table(source):
    staging = {"news": NEWS, "trends": TRENDS, "serpapi": SERPAPI}[source]

    expected = set(staging) - SILVER_DROPS[source] | SILVER_ADDS[source]

    assert set(TABLES[SILVER[source]]) == expected
