"""Read the raw tables in Redshift as the DataFrames the raw files used to give.

The rows come back with the same columns and types as pd.read_csv with the schemas,
so cleaning works the same whether the data comes from Redshift or from the files.
"""

import json
import os

import pandas as pd
import psycopg2
from psycopg2 import sql

from trends_vs_news_ar.initial_load import newest_first, serpapi_frame
from trends_vs_news_ar.schemas import NEWS_RAW, TRENDS_RAW, check
from trends_vs_news_ar.warehouse import connect, safe_error, table_name

# When the same row is in two files, combine() keeps the first one. Files that cover
# fewer days come first, then by name, newest first. trends_2026-12-12_2026-12-12.csv
# (one day, downloaded again on 17 Dec) wins over trends_2026-12-12_2026-12-13.csv
# (downloaded on 14 Dec). The download time of a CSV is not stored, so the number of
# days is what tells them apart. Names end in _YYYY-MM-DD_YYYY-MM-DD.csv.
FILE_ORDER = sql.SQL(
    "DATEDIFF(day, LEFT(RIGHT({file}, 25), 10)::DATE, LEFT(RIGHT({file}, 14), 10)::DATE),"
    " {file} DESC"
).format(file=sql.Identifier("source_file"))


def read_csv_table(cur, schema: str, table: str, types: dict[str, str]) -> pd.DataFrame:
    """The original columns of a raw CSV table, typed as read_csv would type them."""
    cur.execute(
        sql.SQL("SELECT {} FROM {} ORDER BY {}").format(
            sql.SQL(", ").join(map(sql.Identifier, types)),
            table_name(schema, table),
            FILE_ORDER,
        )
    )
    df = pd.DataFrame(cur.fetchall(), columns=list(types)).astype(types)
    check(df, types, table)
    return df


def read_raw_news(cur, schema: str) -> pd.DataFrame:
    """raw_news as pd.read_csv(dtype=NEWS_RAW) gave it; an empty title stays missing."""
    return read_csv_table(cur, schema, "raw_news", NEWS_RAW)


def read_raw_trends(cur, schema: str) -> pd.DataFrame:
    """raw_google_trends as pd.read_csv(dtype=TRENDS_RAW) gave it."""
    return read_csv_table(cur, schema, "raw_google_trends", TRENDS_RAW)


def read_raw_serpapi(cur, schema: str) -> list[pd.DataFrame]:
    """One DataFrame per SerpApi download, newest first. SUPER comes back as text."""
    cur.execute(
        sql.SQL("SELECT {} FROM {}").format(
            sql.Identifier("payload"), table_name(schema, "raw_serpapi")
        )
    )
    return newest_first([serpapi_frame(json.loads(row[0])) for row in cur.fetchall()])


def read_raw() -> tuple[pd.DataFrame, pd.DataFrame, list[pd.DataFrame]]:
    """News, trends and SerpApi downloads from the raw tables, in one connection."""
    schema = os.environ["REDSHIFT_SCHEMA"]
    try:
        conn = connect()
    except psycopg2.Error as error:
        raise SystemExit(f"Redshift connection failed: {safe_error(error)}") from None
    try:
        with conn.cursor() as cur:
            return (
                read_raw_news(cur, schema),
                read_raw_trends(cur, schema),
                read_raw_serpapi(cur, schema),
            )
    except psycopg2.Error as error:
        raise SystemExit(
            f"Reading the raw tables failed: {safe_error(error)}"
        ) from None
    finally:
        conn.close()
