import pandas as pd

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
