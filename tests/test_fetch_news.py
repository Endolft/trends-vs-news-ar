from datetime import date, timedelta
from itertools import pairwise

import pytest

from trends_vs_news_ar.fetch_news import date_chunks


@pytest.mark.parametrize(
    ("end", "expected"),
    [
        pytest.param(
            date(2026, 11, 12),
            [
                (date(2026, 11, 1), date(2026, 11, 5)),
                (date(2026, 11, 6), date(2026, 11, 10)),
                (date(2026, 11, 11), date(2026, 11, 12)),
            ],
            id="twelve_days_last_chunk_is_shorter",
        ),
        pytest.param(
            date(2026, 11, 10),
            [
                (date(2026, 11, 1), date(2026, 11, 5)),
                (date(2026, 11, 6), date(2026, 11, 10)),
            ],
            id="exact_multiple_has_no_extra_chunk",
        ),
        pytest.param(
            date(2026, 11, 1),
            [(date(2026, 11, 1), date(2026, 11, 1))],
            id="single_day",
        ),
    ],
)
def test_date_chunks_splits_the_range(end, expected):
    assert date_chunks(date(2026, 11, 1), end, days=5) == expected


# A gap would lose a day of news; an overlap would download it twice.
def test_chunks_have_no_gaps_or_overlaps():
    chunks = date_chunks(date(2026, 11, 6), date(2026, 12, 11), days=5)

    for (_, previous_end), (next_start, _) in pairwise(chunks):
        assert next_start == previous_end + timedelta(days=1)


def test_days_must_be_positive():
    with pytest.raises(ValueError):
        date_chunks(date(2026, 11, 1), date(2026, 11, 2), days=0)
