from psycopg2 import sql

from trends_vs_news_ar.warehouse import (
    batches,
    create_table_sql,
    delete_day_sql,
    insert_sql,
)


def render(query: sql.Composable) -> str:
    """Roughly the SQL psycopg2 would send. The real one needs a connection."""
    if isinstance(query, sql.Composed):
        return "".join(render(part) for part in query.seq)
    if isinstance(query, sql.Identifier):
        return ".".join(f'"{name}"' for name in query.strings)
    return query.string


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


# loaded_at is left out, so Redshift fills it with the load time.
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
