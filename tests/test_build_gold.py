import re
from datetime import date

import psycopg2
import pytest
from helpers import FakeConnection, render

from trends_vs_news_ar import build_gold as gold
from trends_vs_news_ar import warehouse
from trends_vs_news_ar.warehouse import TABLES, create_table_sql

DAY = date(2026, 12, 10)


def target(text: str) -> tuple[str, str]:
    """Return the action and table of a statement, e.g. ("DELETE FROM", "gold_...")."""
    return re.search(r'(DELETE FROM|INSERT INTO) "1schema"\."(\w+)"', text).groups()


def test_each_table_is_deleted_before_it_is_built_and_committed_once():
    conn = FakeConnection()
    days = [DAY, date(2026, 12, 11)]

    rows = gold.build_gold(conn, "1schema", days)

    expected = []
    for day in days:
        for table in gold.GOLD:
            expected += [
                (("DELETE FROM", table), (day,)),
                (("INSERT INTO", table), {"day": day}),
            ]
    assert [(target(text), params) for text, params in conn.executed] == expected
    assert conn.commits == 1
    assert rows == dict.fromkeys(gold.GOLD, 3 * len(days))


def test_an_error_rolls_back_and_commits_nothing():
    conn = FakeConnection(fail_on='INSERT INTO "s"."gold_trend_coverage"')

    with pytest.raises(psycopg2.Error):
        gold.build_gold(conn, "s", [DAY])

    assert conn.rollbacks == 1
    assert conn.commits == 0


def test_a_day_without_silver_rows_builds_nothing(monkeypatch):
    conn = FakeConnection(silver_days=[])
    monkeypatch.setenv("REDSHIFT_SCHEMA", "s")
    monkeypatch.setattr(warehouse, "connect", lambda: conn)

    with pytest.raises(SystemExit, match="2026-12-10. Nothing built"):
        gold.main(["--day", "2026-12-10"])

    assert all(text.startswith("SELECT DISTINCT") for text, _ in conn.executed)
    assert conn.commits == 0


def test_a_range_skips_the_days_without_silver_rows(monkeypatch, capsys):
    conn = FakeConnection(silver_days=[date(2026, 12, 11)])
    monkeypatch.setenv("REDSHIFT_SCHEMA", "s")
    monkeypatch.setattr(warehouse, "connect", lambda: conn)

    gold.main(["--from", "2026-12-10", "--to", "2026-12-11"])

    deleted = {params for text, params in conn.executed if text.startswith("DELETE")}
    assert deleted == {(date(2026, 12, 11),)}
    assert (
        "Skipped, no news or trends rows in silver: 2026-12-10"
        in capsys.readouterr().out
    )


def test_the_coverage_table_has_its_columns_in_order():
    assert list(TABLES["gold_trend_coverage"]) == [
        "date",
        "term",
        "outlet",
        "trend_rank",
        "term_source",
        "active",
        "search_volume",
        "increase_percentage",
        "categories",
        "start_utc",
        "end_utc",
        "duration_minutes",
        "notes_about_term",
        "total_outlet_notes_day",
    ]


def test_gold_tables_have_their_types_sortkey_and_loaded_at():
    coverage = render(create_table_sql("s", "gold_trend_coverage"))

    assert '"term_source" VARCHAR(16)' in coverage
    assert "in_serpapi" not in coverage
    assert '"search_volume" BIGINT' in coverage
    assert '"duration_minutes" INTEGER' in coverage
    assert '"total_outlet_notes_day" INTEGER' in coverage
    for table in gold.GOLD:
        ddl = render(create_table_sql("s", table))
        assert '"loaded_at" TIMESTAMP DEFAULT GETDATE()' in ddl
        assert ddl.endswith('SORTKEY ("date")')


def test_the_sql_file_has_exactly_one_insert_per_gold_table(tmp_path):
    text = gold.SQL_FILE.read_text(encoding="utf-8")

    assert sorted(re.findall(r"INSERT INTO \{(\w+)\}", text)) == sorted(gold.GOLD)

    twice = tmp_path / "twice.sql"
    twice.write_text(text + ";\n" + text)
    with pytest.raises(ValueError, match="exactly one INSERT"):
        gold.load_statements(twice)


# load_statements splits at every semicolon, so one inside a comment would leave half
# of the comment as SQL.
def test_each_statement_starts_with_insert_once_its_comments_are_removed():
    for table, text in gold.load_statements().items():
        code = re.sub(r"--.*", "", text).strip()
        assert code.startswith("INSERT INTO {" + table + "}")


# Python reads every brace: only table names may go between them.
def test_the_sql_file_only_has_braces_around_table_names():
    text = gold.SQL_FILE.read_text(encoding="utf-8")

    assert set(re.findall(r"\{(\w+)\}", text)) <= set(TABLES)
    assert not re.search(r"[{}]", re.sub(r"\{\w+\}", "", text))


def test_the_sql_file_has_the_day_parameter_and_no_stray_percent():
    statements = gold.load_statements()

    for table, text in statements.items():
        assert "%(day)s" in text
        assert "%" not in text.replace("%(day)s", "")
        columns = text.split("INSERT INTO {" + table + "}")[1].split(")")[0]
        assert [c.strip(" (\n") for c in columns.split(",")] == list(TABLES[table])


def test_silver_days_are_those_with_rows_in_every_required_table():
    days = {
        "silver_news": [date(2026, 12, 10), date(2026, 12, 11)],
        "silver_google_trends": [date(2026, 12, 11), date(2026, 12, 12)],
    }
    conn = FakeConnection()
    with conn.cursor() as cur:
        cur.fetchall = lambda: [(d,) for d in days[conn.executed[-1][0].split('"')[5]]]
        ready = gold.silver_days(cur, "s", date(2026, 12, 10), date(2026, 12, 12))

    assert ready == {date(2026, 12, 11)}


def test_build_gold_takes_a_day_or_a_range():
    assert gold.parse_args(["--day", "2026-12-10"], "x") == ([DAY], True)
    assert gold.parse_args(["--from", "2026-12-10", "--to", "2026-12-11"], "x") == (
        [DAY, date(2026, 12, 11)],
        False,
    )


def test_the_outlet_table_has_its_types_and_is_built_with_the_rest():
    ddl = render(create_table_sql("s", "gold_outlet_daily"))

    assert ddl == (
        'CREATE TABLE IF NOT EXISTS "s"."gold_outlet_daily" ("date" DATE, '
        '"outlet" VARCHAR(256), "total_notes" INTEGER, "notes_with_trend" INTEGER, '
        '"loaded_at" TIMESTAMP DEFAULT GETDATE()) SORTKEY ("date")'
    )
    assert "gold_outlet_daily" in gold.GOLD
    assert "gold_outlet_daily" in gold.load_statements()


def test_serpapi_defines_the_terms_when_complete_and_bigquery_otherwise():
    text = gold.load_statements()["gold_trend_coverage"]
    detail = text.split("term_detail AS (")[1].split("\n),")[0]
    serpapi, bigquery = detail.split("UNION ALL")

    assert "'serpapi' AS term_source" in serpapi
    assert "FROM serpapi_one AS s" in serpapi
    assert "LEFT JOIN trend_ranks AS r" in serpapi
    assert "WHERE st.complete" in serpapi
    assert "'bigquery' AS term_source" in bigquery
    assert "FROM trends AS t" in bigquery
    assert "WHERE NOT st.complete" in bigquery
    serpapi_columns = ["active", "search_volume", "increase_percentage", "categories"]
    serpapi_columns += ["start_utc", "end_utc", "duration_minutes"]
    for column in serpapi_columns:
        assert f"NULL AS {column}" in bigquery
    assert "FROM term_detail AS d\n    JOIN news AS n" in text


def test_the_outlet_table_uses_the_term_list_of_the_coverage_table():
    text = gold.load_statements()["gold_outlet_daily"]
    terms = text.split("WITH terms AS (")[1].split("\n),")[0]

    assert "FROM {gold_trend_coverage}" in terms
    assert "silver_google_trends" not in text
    assert "silver_serpapi_trends" not in text
    # It reads the coverage rows of the day, so coverage has to be built first.
    assert gold.GOLD.index("gold_trend_coverage") < gold.GOLD.index("gold_outlet_daily")


def test_in_serpapi_is_gone():
    assert "in_serpapi" not in gold.SQL_FILE.read_text(encoding="utf-8")
    assert "in_serpapi" not in TABLES["gold_trend_coverage"]
