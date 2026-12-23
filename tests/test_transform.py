import pytest
from helpers import RawTablesConnection

from trends_vs_news_ar import transform, warehouse


# The raw tables hold one news item, one trend and one SerpApi download of 9 Dec 2026.
@pytest.fixture
def folders(monkeypatch, tmp_path):
    staging = tmp_path / "staging"
    monkeypatch.setenv("REDSHIFT_SCHEMA", "s")
    monkeypatch.setattr(warehouse, "connect", RawTablesConnection)
    monkeypatch.setattr(transform, "STAGING_DIR", staging)
    return staging


def read_files(staging) -> dict[str, bytes]:
    return {p.parent.name: p.read_bytes() for p in staging.glob("*/date=*.parquet")}


# Airflow may run the same day again after a retry; the files must not change.
def test_running_the_same_day_twice_gives_the_same_files(folders):
    transform.main(["--day", "2026-12-09"])
    first = read_files(folders)
    transform.main(["--day", "2026-12-09"])

    assert sorted(first) == ["news", "serpapi", "trends"]
    assert read_files(folders) == first


# An empty day would load zeros that look real; it must stop the DAG instead.
def test_a_day_without_rows_fails_and_writes_nothing(folders):
    with pytest.raises(SystemExit, match="no rows for 2026-12-10"):
        transform.main(["--day", "2026-12-10"])

    assert read_files(folders) == {}
