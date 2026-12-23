import io
import json
from datetime import date

import pandas as pd
from helpers import NEWS_CSV, TRENDS_CSV, RawTablesConnection, download

from trends_vs_news_ar import read_raw, transform, warehouse
from trends_vs_news_ar.schemas import NEWS_RAW, TRENDS_RAW


def test_csv_tables_have_the_types_read_csv_gave():
    with RawTablesConnection().cursor() as cur:
        news = read_raw.read_raw_news(cur, "s")
        trends = read_raw.read_raw_trends(cur, "s")

    pd.testing.assert_frame_equal(
        news, pd.read_csv(io.StringIO(NEWS_CSV), dtype=NEWS_RAW)
    )
    pd.testing.assert_frame_equal(
        trends, pd.read_csv(io.StringIO(TRENDS_CSV), dtype=TRENDS_RAW)
    )
    assert news["title"].isna().tolist() == [False, True]


def test_rows_come_in_a_fixed_file_order():
    conn = RawTablesConnection()
    with conn.cursor() as cur:
        read_raw.read_raw_trends(cur, "s")

    query = conn.executed[0][0]
    assert query.startswith(
        'SELECT "refresh_date", "term", "mejor_puesto", "regiones" '
        'FROM "s"."raw_google_trends" ORDER BY DATEDIFF(day, '
    )
    assert query.endswith('"source_file" DESC')


def test_serpapi_text_is_parsed_and_the_newest_download_comes_first():
    older = download("2026-12-10 03:00:30 UTC", 100)
    newer = download("2026-12-14 03:43:07 UTC", 500)
    conn = RawTablesConnection(
        {"raw_serpapi": [(json.dumps(older),), (json.dumps(newer),)]}
    )

    with conn.cursor() as cur:
        frames = read_raw.read_raw_serpapi(cur, "s")

    assert [df["search_volume"].iloc[0] for df in frames] == [500, 100]
    assert frames[0]["categories"].iloc[0] == [{"id": 17, "name": "Sports"}]


def test_load_clean_reads_the_raw_tables(monkeypatch):
    monkeypatch.setenv("REDSHIFT_SCHEMA", "s")
    monkeypatch.setattr(warehouse, "connect", RawTablesConnection)

    tables = transform.load_clean()

    assert "Tensión" in tables["news"]["title"].tolist()
    assert tables["trends"]["term"].tolist() == ["duki"]
    assert tables["serpapi"]["date"].tolist() == [date(2026, 12, 9)]
