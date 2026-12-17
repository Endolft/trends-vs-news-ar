import json

import pytest

from trends_vs_news_ar import initial_load, transform


def write_raw(folder) -> None:
    """One news item, one trend and one SerpApi download, all of 9 Dec 2026."""
    (folder / "news_2026-12-09_2026-12-09.csv").write_text(
        "seen_at,outlet,title,url\n20261209150000,tn.com.ar,Nota,https://tn.com.ar/nota\n"
    )
    (folder / "trends_2026-12-09_2026-12-09.csv").write_text(
        "refresh_date,term,mejor_puesto,regiones\n2026-12-09,duki,1,24\n"
    )
    (folder / "serpapi").mkdir()
    download = {
        "search_metadata": {
            "status": "Success",
            "created_at": "2026-12-10 03:00:30 UTC",
        },
        "search_parameters": {"hours": 24},
        "trending_searches": [
            {
                "query": "duki",
                "start_timestamp": 1796828400,  # 9 Dec 2026, 12:00 in Argentina
                "end_timestamp": 1796835600,
                "active": False,
                "search_volume": 20000,
                "increase_percentage": 1000,
                "categories": [{"id": 17, "name": "Sports"}],
            }
        ],
    }
    (folder / "serpapi" / "2026-12-10.json").write_text(json.dumps(download))


@pytest.fixture
def folders(monkeypatch, tmp_path):
    raw, staging = tmp_path / "raw", tmp_path / "staging"
    raw.mkdir()
    write_raw(raw)
    monkeypatch.setattr(initial_load, "RAW_DIR", raw)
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
