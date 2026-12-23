import psycopg2
import pytest
from helpers import FakeConnection, render

from trends_vs_news_ar import warehouse
from trends_vs_news_ar.warehouse import (
    batches,
    create_table_sql,
    delete_day_sql,
    insert_sql,
)


# The schema starts with a digit: unquoted, Redshift rejects it.
def test_the_schema_and_table_are_quoted():
    ddl = render(create_table_sql("1schema", "silver_news"))

    assert ddl.startswith('CREATE TABLE IF NOT EXISTS "1schema"."silver_news" (')


def test_create_table_has_the_types_sortkey_and_loaded_at():
    ddl = render(create_table_sql("s", "silver_serpapi_trends"))

    assert '"end_utc" TIMESTAMP' in ddl
    assert '"categories" VARCHAR(1024)' in ddl
    assert '"loaded_at" TIMESTAMP DEFAULT GETDATE()' in ddl
    assert ddl.endswith('SORTKEY ("date")')


def test_insert_lists_the_columns_without_loaded_at():
    query = render(insert_sql("s", "silver_google_trends"))

    assert query == (
        'INSERT INTO "s"."silver_google_trends" '
        '("refresh_date", "term", "mejor_puesto", "regiones") VALUES %s'
    )


def test_delete_uses_the_day_column_of_each_table():
    query = render(delete_day_sql("s", "silver_google_trends"))

    assert query == 'DELETE FROM "s"."silver_google_trends" WHERE "refresh_date" = %s'


def test_batches_keep_every_row_in_order():
    rows = [(i,) for i in range(2500)]

    parts = list(batches(rows, size=1000))

    assert [len(part) for part in parts] == [1000, 1000, 500]
    assert [row for part in parts for row in part] == rows


# psycopg2 messages can name the host or schema, so only the error type is shown.
def test_redshift_errors_exit_without_the_message_and_close(monkeypatch):
    conn = FakeConnection()
    monkeypatch.setattr(warehouse, "connect", lambda: conn)

    with pytest.raises(SystemExit) as exit_info, warehouse.redshift("Load failed"):
        raise psycopg2.Error("secret-host")

    assert str(exit_info.value) == "Load failed: Error (code none)"
    assert conn.closed
