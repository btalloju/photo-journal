from datetime import UTC, date, datetime

import pytest

from core.services.wrapped import (
    WrappedRow,
    camera_name,
    clean_title,
    longest_streak,
    pick_top,
    quote_from_critique,
    summarize_months,
)


def _row(when: datetime, rating: float | None = None, **kw: object) -> WrappedRow:
    return WrappedRow(taken_at=when, rating=rating, **kw)  # type: ignore[arg-type]


def test_longest_streak_counts_consecutive_days_once() -> None:
    days = {date(2026, 1, 31), date(2026, 2, 1), date(2026, 2, 2), date(2026, 5, 1)}
    assert longest_streak(days) == 3
    assert longest_streak({date(2026, 1, 1)}) == 1
    assert longest_streak(set()) == 0


def test_months_without_ratings_have_no_average() -> None:
    months = summarize_months(
        [
            _row(datetime(2026, 3, 1, tzinfo=UTC), 7.0),
            _row(datetime(2026, 3, 2, tzinfo=UTC), 8.0),
            _row(datetime(2026, 4, 1, tzinfo=UTC)),
        ]
    )
    assert len(months) == 12
    assert (months[2].photo_count, months[2].average_rating) == (2, 7.5)
    assert (months[3].photo_count, months[3].average_rating) == (1, None)
    assert (months[0].photo_count, months[0].average_rating) == (0, None)


def test_top_spreads_ties_over_days_but_never_skips_a_higher_rating() -> None:
    def at(day: int, hour: int, rating: float) -> WrappedRow:
        return _row(datetime(2026, 1, day, hour, tzinfo=UTC), rating)

    a, b, c = at(1, 9, 8.5), at(1, 10, 8.5), at(2, 9, 8.5)
    low = at(3, 9, 8.0)
    assert pick_top([low, b, a, c], 4) == [a, c, b, low]
    assert pick_top([_row(datetime(2026, 1, 1, tzinfo=UTC))], 5) == []


@pytest.mark.parametrize(
    ("critique", "expected"),
    [
        (
            "A gate.\n\n**What works:** the *symmetry* is exact. More text.",
            "The symmetry is exact.",
        ),
        ("What works: better than QQ7X in every way. Next.", None),
        ("Just a description, no label.", None),
        (None, None),
        (
            "What works: this is a patient use of rhythm — "
            + "one arch after another " * 12
            + ".",
            "This is a patient use of rhythm.",
        ),
    ],
)
def test_quote_from_critique(critique: str | None, expected: str | None) -> None:
    assert quote_from_critique(critique) == expected


def test_long_quote_without_a_clause_break_is_cut_at_a_word() -> None:
    quote = quote_from_critique("What works: " + "lovely " * 60 + "end.")
    assert quote is not None
    assert len(quote) <= 201
    assert quote.endswith("lovely…")


@pytest.mark.parametrize(
    ("make", "model", "expected"),
    [
        ("FUJIFILM", "X-T5", "Fujifilm X-T5"),
        ("NIKON CORPORATION", "NIKON Z 6", "NIKON Z 6"),
        ("Apple", "iPhone 15", "iPhone 15"),
        (None, "X100V", "X100V"),
        ("Leica", None, "Leica"),
        (None, None, None),
    ],
)
def test_camera_name(make: str | None, model: str | None, expected: str | None) -> None:
    assert camera_name(make, model) == expected


def test_long_quote_is_not_cut_inside_an_aside() -> None:
    quote = quote_from_critique(
        "What works: the market stall behind her — crates, ropes — " + "adds texture " * 20 + "."
    )
    assert quote is not None
    assert quote.startswith("The market stall behind her — crates, ropes — adds")
    assert quote.endswith("…")


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        (
            "the old ferryman from QQ7X, seen between two wooden posts",
            "the old ferryman, seen between two wooden posts",
        ),
        (
            "the same quiet pier as 8KKT, now with anglers",
            "the same quiet pier, now with anglers",
        ),
        ("Kite surfer, near-repeat of 2Q7B", "Kite surfer"),
        (
            "Harbour lights at dusk — a darker companion to M3PL that trades detail",
            "Harbour lights at dusk",
        ),
        ("near-repeat of 2Q7B", None),
        ('an "OPEN LATE TEAS" sign', 'an "OPEN LATE TEAS" sign'),
        ("fireworks from 2026", "fireworks from 2026"),
        (None, None),
    ],
)
def test_clean_title(title: str | None, expected: str | None) -> None:
    assert clean_title(title) == expected
