from datetime import date
from pathlib import Path

import psycopg2
import pytest
from helpers import FakeConnection, render

from trends_vs_news_ar import load_raw as raw
from trends_vs_news_ar import warehouse
from trends_vs_news_ar.warehouse import create_table_sql

NEWS_CSV = (
    "seen_at,outlet,title,url\n"
    "20261212030000,tn.com.ar,Tensi&#xF3;n en la mesa,https://tn.com.ar/a\n"
    "20261212040000,lanacion.com.ar,,https://www.lanacion.com.ar/b\n"
)


class RawConnection(FakeConnection):
    """Answers SELECT DISTINCT source_file with the files in `loaded` for that table."""

    def __init__(self, loaded=None, **kwargs):
        super().__init__(**kwargs)
        self.loaded = loaded or {}

    def cursor(self):
        cur = super().cursor()
        conn = self

        def fetchall():
            table = conn.executed[-1][0].split('."')[1].rstrip('"')
            return [(name,) for name in conn.loaded.get(table, [])]

        cur.fetchall = fetchall
        return cur


@pytest.fixture
def raw_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(raw, "RAW_DIR", tmp_path)
    (tmp_path / "serpapi").mkdir()
    return tmp_path


@pytest.fixture
def inserted(monkeypatch):
    """Rows given to the batched insert, by table: execute_values needs a real cursor."""
    rows = {}
    monkeypatch.setattr(
        raw,
        "insert",
        lambda cur, schema, table, r: rows.setdefault(table, []).extend(r),
    )
    return rows


def test_the_file_date_comes_from_the_name():
    assert raw.file_date(Path("news_2026-12-12_2026-12-13.csv")) == date(2026, 12, 13)
    assert raw.file_date(Path("trends_2026-11-08_2026-12-07.csv")) == date(2026, 12, 7)
    assert raw.file_date(Path("2026-12-12_48h.json")) == date(2026, 12, 12)
    assert raw.file_date(Path("2026-12-19.json")) == date(2026, 12, 19)


def test_before_keeps_only_older_files(raw_dir):
    (raw_dir / "news_2026-12-11_2026-12-12.csv").write_text(NEWS_CSV)
    (raw_dir / "news_2026-12-13_2026-12-13.csv").write_text(NEWS_CSV)
    (raw_dir / "serpapi" / "2026-12-12_48h.json").write_text("{}")
    (raw_dir / "serpapi" / "2026-12-13.json").write_text("{}")

    files = raw.raw_files(before=date(2026, 12, 13))

    assert [p.name for p in files["raw_news"]] == ["news_2026-12-11_2026-12-12.csv"]
    assert [p.name for p in files["raw_serpapi"]] == ["2026-12-12_48h.json"]


def test_csv_rows_are_kept_as_written(raw_dir):
    path = raw_dir / "news_2026-12-12_2026-12-12.csv"
    path.write_text(NEWS_CSV)

    rows = raw.csv_rows(path, "raw_news")

    assert rows == [
        (
            20261212030000,
            "tn.com.ar",
            "Tensi&#xF3;n en la mesa",
            "https://tn.com.ar/a",
            path.name,
        ),
        (
            20261212040000,
            "lanacion.com.ar",
            None,
            "https://www.lanacion.com.ar/b",
            path.name,
        ),
    ]


def test_only_pending_files_are_loaded(raw_dir, inserted):
    for name in ("news_2026-12-11_2026-12-11.csv", "news_2026-12-12_2026-12-12.csv"):
        (raw_dir / name).write_text(NEWS_CSV)
    conn = RawConnection(loaded={"raw_news": ["news_2026-12-11_2026-12-11.csv"]})

    summary = raw.load_raw(conn, "s", raw.raw_files())

    assert {row[-1] for row in inserted["raw_news"]} == {
        "news_2026-12-12_2026-12-12.csv"
    }
    assert summary["raw_news"] == (1, 1, 2)
    assert conn.commits == 1


def test_serpapi_goes_in_whole_with_json_parse(raw_dir, inserted):
    path = raw_dir / "serpapi" / "2026-12-19.json"
    path.write_text('{"trending_searches": []}')
    conn = RawConnection()

    summary = raw.load_raw(conn, "s", raw.raw_files())

    text, params = conn.executed[-1]
    assert text == (
        'INSERT INTO "s"."raw_serpapi" ("source_file", "payload") '
        "VALUES (%s, JSON_PARSE(%s))"
    )
    assert params == ("2026-12-19.json", '{"trending_searches": []}')
    assert summary["raw_serpapi"] == (1, 0, 1)
    assert conn.commits == 1


def test_an_error_rolls_back_and_commits_nothing(raw_dir, inserted):
    (raw_dir / "serpapi" / "2026-12-19.json").write_text("{}")
    conn = RawConnection(fail_on="JSON_PARSE")

    with pytest.raises(psycopg2.Error):
        raw.load_raw(conn, "s", raw.raw_files())

    assert conn.rollbacks == 1
    assert conn.commits == 0


def test_raw_tables_are_sorted_by_source_file():
    ddl = render(create_table_sql("s", "raw_serpapi"))

    assert '"payload" SUPER' in ddl
    assert '"loaded_at" TIMESTAMP DEFAULT GETDATE()' in ddl
    assert ddl.endswith('SORTKEY ("source_file")')


def test_only_loads_just_that_file_and_it_must_be_pending(
    raw_dir, inserted, monkeypatch
):
    (raw_dir / "news_2026-12-12_2026-12-12.csv").write_text(NEWS_CSV)
    (raw_dir / "serpapi" / "2026-12-18.json").write_text("{}")
    (raw_dir / "serpapi" / "2026-12-19.json").write_text("{}")
    conn = RawConnection(loaded={"raw_serpapi": ["2026-12-18.json"]})
    monkeypatch.setenv("REDSHIFT_SCHEMA", "s")
    monkeypatch.setattr(warehouse, "connect", lambda: conn)

    raw.main(["--only", "2026-12-19.json"])

    loaded = [params[0] for text, params in conn.executed if "JSON_PARSE" in text]
    assert loaded == ["2026-12-19.json"]
    assert inserted == {}
    assert conn.commits == 1

    with pytest.raises(SystemExit, match="2026-12-18.json is already loaded"):
        raw.main(["--only", "2026-12-18.json"])
    with pytest.raises(SystemExit, match="missing.json is not a raw file"):
        raw.main(["--only", "missing.json"])


def test_trends_ranks_and_regions_are_integers(raw_dir):
    path = raw_dir / "trends_2026-12-12_2026-12-12.csv"
    path.write_text(
        "refresh_date,term,mejor_puesto,regiones\n2026-12-12,unión - vélez,4,24\n"
    )

    rows = raw.csv_rows(path, "raw_google_trends")

    assert rows == [("2026-12-12", "unión - vélez", 4, 24, path.name)]
    assert all(type(v) is int for v in rows[0][2:4])


def test_a_csv_with_other_columns_fails(raw_dir):
    path = raw_dir / "news_2026-12-12_2026-12-12.csv"
    path.write_text(
        "seen_at,outlet,url\n20261212030000,tn.com.ar,https://tn.com.ar/a\n"
    )

    with pytest.raises(ValueError, match="expected columns"):
        raw.csv_rows(path, "raw_news")
