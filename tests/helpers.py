"""Shared by the tests: SQL rendering and fake Redshift connections.

No test needs Redshift: the fakes record what would be sent and return fixed rows.
"""

import json

import psycopg2
from psycopg2 import sql


def render(query: sql.Composable) -> str:
    """Roughly the SQL psycopg2 would send. The real one needs a connection."""
    if isinstance(query, sql.Composed):
        return "".join(render(part) for part in query.seq)
    if isinstance(query, sql.Identifier):
        return ".".join(f'"{name}"' for name in query.strings)
    return query.string


class FakeCursor:
    """Records each statement; fails on the first one that contains `fail_on`."""

    def __init__(self, conn):
        self.conn = conn
        self.rowcount = 3

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query, params=None):
        text = render(query)
        if self.conn.fail_on and self.conn.fail_on in text:
            raise psycopg2.Error("boom")
        self.conn.executed.append((text, params))

    def fetchall(self):
        return [(day,) for day in self.conn.silver_days]


class FakeConnection:
    def __init__(self, fail_on=None, silver_days=()):
        self.fail_on = fail_on
        self.silver_days = silver_days
        self.executed = []
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


NEWS_CSV = (
    "seen_at,outlet,title,url\n"
    "20261209150000,tn.com.ar,Tensi&#xF3;n,https://tn.com.ar/nota\n"
    "20261209160000,lanacion.com.ar,,https://www.lanacion.com.ar/b\n"
)
TRENDS_CSV = "refresh_date,term,mejor_puesto,regiones\n2026-12-09,duki,1,24\n"


def download(created_at: str, volume: int) -> dict:
    """A SerpApi response with one trend of 9 Dec 2026, 12:00 to 14:00 in Argentina."""
    return {
        "search_metadata": {"status": "Success", "created_at": created_at},
        "search_parameters": {"hours": 24},
        "trending_searches": [
            {
                "query": "duki",
                "start_timestamp": 1796828400,
                "end_timestamp": 1796835600,
                "active": False,
                "search_volume": volume,
                "increase_percentage": 1000,
                "categories": [{"id": 17, "name": "Sports"}],
            }
        ],
    }


def csv_rows(text: str) -> list[tuple]:
    """The rows Redshift returns for a CSV loaded by load_raw: empty fields are None."""
    lines = text.strip().split("\n")[1:]
    return [
        tuple(
            None if v == "" else int(v) if v.isdigit() else v for v in line.split(",")
        )
        for line in lines
    ]


# What the raw tables hold: one day of each source.
RAW_TABLES = {
    "raw_news": csv_rows(NEWS_CSV),
    "raw_google_trends": csv_rows(TRENDS_CSV),
    "raw_serpapi": [(json.dumps(download("2026-12-10 03:00:30 UTC", 20000)),)],
}


class RawTablesConnection(FakeConnection):
    """Answers each SELECT with the rows of the raw table it reads."""

    def __init__(self, tables=None):
        super().__init__()
        self.tables = RAW_TABLES if tables is None else tables

    def cursor(self):
        cur = super().cursor()
        conn = self

        def fetchall():
            table = conn.executed[-1][0].split(" FROM ")[1].split('"')[3]
            return conn.tables[table]

        cur.fetchall = fetchall
        return cur
