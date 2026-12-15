import json
from datetime import date

import pandas as pd

from trends_vs_news_ar import initial_load
from trends_vs_news_ar.initial_load import combine

KEY = ["refresh_date", "term"]


def make_trends(*rows: tuple[str, str, int]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["refresh_date", "term", "mejor_puesto"])


def test_combine_drops_rows_repeated_across_files():
    first = make_trends(("2026-11-06", "duki", 1), ("2026-11-07", "duki", 2))
    second = make_trends(("2026-11-07", "duki", 9), ("2026-11-07", "vitico", 3))

    result = combine([first, second], key=KEY, sort_by=KEY)

    assert len(result) == 3
    assert not result.duplicated(subset=KEY).any()


# The same term on two days, or two terms on one day, are different trends.
def test_combine_keeps_rows_that_share_only_part_of_the_key():
    df = make_trends(
        ("2026-11-06", "duki", 1),
        ("2026-11-07", "duki", 1),
        ("2026-11-06", "vitico", 2),
    )

    assert len(combine([df], key=KEY, sort_by=KEY)) == 3


def write_download(
    folder, name: str, created_at: str, volume: int, hours: int = 24
) -> None:
    response = {
        "search_metadata": {"status": "Success", "created_at": created_at},
        "search_parameters": {"hours": hours},
        "trending_searches": [
            {
                "query": "duki",
                "start_timestamp": 1797093600,  # 12 Dec 2026, 13:40 in Argentina
                "end_timestamp": 1797097200,
                "search_volume": volume,
            }
        ],
    }
    (folder / name).write_text(json.dumps(response))


# Same files as the real 12 Dec downloads: the names do not follow download order.
def test_combine_keeps_the_newest_download_of_the_same_day(monkeypatch, tmp_path):
    monkeypatch.setattr(initial_load, "RAW_DIR", tmp_path)
    (tmp_path / "serpapi").mkdir()
    write_download(
        tmp_path / "serpapi", "2026-12-12.json", "2026-12-12 23:04:50 UTC", 500
    )
    write_download(
        tmp_path / "serpapi", "2026-12-12_48h.json", "2026-12-12 17:58:35 UTC", 100
    )

    result = combine(
        initial_load.load_serpapi(),
        key=["snapshot_date", "query", "start_timestamp"],
        sort_by=["snapshot_date", "start_timestamp"],
    )

    assert result["search_volume"].tolist() == [500]


# Both downloads cover 12 Dec: the daily run and a later catch-up run.
def test_the_newest_download_wins_for_the_same_day(monkeypatch, tmp_path):
    monkeypatch.setattr(initial_load, "RAW_DIR", tmp_path)
    (tmp_path / "serpapi").mkdir()
    write_download(
        tmp_path / "serpapi", "2026-12-13.json", "2026-12-13 03:00:30 UTC", 100
    )
    write_download(
        tmp_path / "serpapi",
        "2026-12-14_168h.json",
        "2026-12-14 03:43:07 UTC",
        500,
        hours=168,
    )

    result = initial_load.serpapi_by_day(initial_load.load_serpapi())

    assert result["date"].tolist() == [date(2026, 12, 12)]
    assert result["search_volume"].tolist() == [500]
    assert result["hours"].tolist() == [168]
