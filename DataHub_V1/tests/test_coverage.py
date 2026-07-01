import pandas as pd

from src.coverage import (
    merge_intervals,
    subtract_covered_intervals,
    is_fully_covered_by_intervals,
)


def test_merge_intervals_minute_continuous():
    intervals = [
        ("2024-01-04 09:30:00", "2024-01-04 09:55:00"),
        ("2024-01-04 10:00:00", "2024-01-04 10:30:00"),
        ("2024-01-04 10:35:00", "2024-01-04 11:00:00"),
    ]

    result = merge_intervals(intervals, freq="5m")

    assert result == [
        (
            pd.Timestamp("2024-01-04 09:30:00"),
            pd.Timestamp("2024-01-04 11:00:00"),
        )
    ]


def test_subtract_no_covered_intervals():
    result = subtract_covered_intervals(
        "2024-01-04 09:30:00",
        "2024-01-04 11:00:00",
        [],
        freq="5m",
    )

    assert result == [
        (
            pd.Timestamp("2024-01-04 09:30:00"),
            pd.Timestamp("2024-01-04 11:00:00"),
        )
    ]


def test_subtract_middle_covered_interval_get_left_and_right_gaps():
    result = subtract_covered_intervals(
        "2024-01-04 09:30:00",
        "2024-01-04 11:00:00",
        [
            (
                "2024-01-04 10:00:00",
                "2024-01-04 10:30:00",
            )
        ],
        freq="5m",
    )

    assert result == [
        (
            pd.Timestamp("2024-01-04 09:30:00"),
            pd.Timestamp("2024-01-04 09:55:00"),
        ),
        (
            pd.Timestamp("2024-01-04 10:35:00"),
            pd.Timestamp("2024-01-04 11:00:00"),
        ),
    ]


def test_subtract_middle_gap():
    result = subtract_covered_intervals(
        "2024-01-04 09:30:00",
        "2024-01-04 11:00:00",
        [
            (
                "2024-01-04 09:30:00",
                "2024-01-04 09:55:00",
            ),
            (
                "2024-01-04 10:30:00",
                "2024-01-04 11:00:00",
            ),
        ],
        freq="5m",
    )

    assert result == [
        (
            pd.Timestamp("2024-01-04 10:00:00"),
            pd.Timestamp("2024-01-04 10:25:00"),
        )
    ]


def test_subtract_fully_covered_minute_intervals():
    result = subtract_covered_intervals(
        "2024-01-04 09:30:00",
        "2024-01-04 11:00:00",
        [
            (
                "2024-01-04 09:30:00",
                "2024-01-04 09:55:00",
            ),
            (
                "2024-01-04 10:00:00",
                "2024-01-04 10:30:00",
            ),
            (
                "2024-01-04 10:35:00",
                "2024-01-04 11:00:00",
            ),
        ],
        freq="5m",
    )

    assert result == []


def test_is_fully_covered_by_intervals_true():
    result = is_fully_covered_by_intervals(
        "2024-01-04 09:30:00",
        "2024-01-04 11:00:00",
        [
            (
                "2024-01-04 09:30:00",
                "2024-01-04 09:55:00",
            ),
            (
                "2024-01-04 10:00:00",
                "2024-01-04 10:30:00",
            ),
            (
                "2024-01-04 10:35:00",
                "2024-01-04 11:00:00",
            ),
        ],
        freq="5m",
    )

    assert result is True


def test_is_fully_covered_by_intervals_false():
    result = is_fully_covered_by_intervals(
        "2024-01-04 09:30:00",
        "2024-01-04 11:00:00",
        [
            (
                "2024-01-04 09:30:00",
                "2024-01-04 09:55:00",
            ),
            (
                "2024-01-04 10:30:00",
                "2024-01-04 11:00:00",
            ),
        ],
        freq="5m",
    )

    assert result is False


def test_daily_fully_covered():
    result = subtract_covered_intervals(
        "2024-01-01",
        "2024-01-31",
        [
            (
                "2024-01-01",
                "2024-01-31",
            )
        ],
        freq="1d",
    )

    assert result == []


def test_daily_right_gap():
    result = subtract_covered_intervals(
        "2024-01-01",
        "2024-02-29",
        [
            (
                "2024-01-01",
                "2024-01-31",
            )
        ],
        freq="1d",
    )

    assert result == [
        (
            pd.Timestamp("2024-02-01 00:00:00"),
            pd.Timestamp("2024-02-29 00:00:00"),
        )
    ]


def test_weekly_right_gap():
    result = subtract_covered_intervals(
        "2024-01-01",
        "2024-01-31",
        [
            (
                "2024-01-01",
                "2024-01-05",
            )
        ],
        freq="1w",
    )

    assert result == [
        (
            pd.Timestamp("2024-01-08 00:00:00"),
            pd.Timestamp("2024-01-31 00:00:00"),
        )
    ]


def test_monthly_right_gap():
    result = subtract_covered_intervals(
        "2024-01-01",
        "2024-03-31",
        [
            (
                "2024-01-01",
                "2024-01-31",
            )
        ],
        freq="1mo",
    )

    assert result == [
        (
            pd.Timestamp("2024-02-01 00:00:00"),
            pd.Timestamp("2024-03-31 00:00:00"),
        )
    ]



def test_merge_intervals_weekly_overlapping():
    result = merge_intervals([
        ("2024-01-01", "2024-01-10"),
        ("2024-01-08", "2024-01-31"),
    ], freq="1w")
    assert len(result) == 1
    assert result[0][0] == pd.Timestamp("2024-01-01")
    assert result[0][1] == pd.Timestamp("2024-01-31")


def test_merge_intervals_monthly_adjacent():
    result = merge_intervals([
        ("2024-01-01", "2024-01-31"),
        ("2024-02-01", "2024-03-31"),
    ], freq="1mo")
    assert len(result) == 1
    assert result[0] == (
        pd.Timestamp("2024-01-01"),
        pd.Timestamp("2024-03-31"),
    )


def test_subtract_no_coverage_1w():
    result = subtract_covered_intervals(
        "2024-01-01", "2024-01-31", [], freq="1w"
    )
    assert len(result) == 1
    assert result[0] == (
        pd.Timestamp("2024-01-01"),
        pd.Timestamp("2024-01-31"),
    )


def test_subtract_no_coverage_1mo():
    result = subtract_covered_intervals(
        "2024-01-01", "2024-06-30", [], freq="1mo"
    )
    assert len(result) == 1
    assert result[0] == (
        pd.Timestamp("2024-01-01"),
        pd.Timestamp("2024-06-30"),
    )


def test_subtract_left_gap_1w():
    result = subtract_covered_intervals(
        "2024-01-01", "2024-01-31",
        [("2024-01-08", "2024-01-31")],
        freq="1w",
    )
    assert len(result) == 1
    assert result[0][0] == pd.Timestamp("2024-01-01")
    assert result[0][1] == pd.Timestamp("2024-01-07")


def test_subtract_left_gap_1mo():
    result = subtract_covered_intervals(
        "2024-01-01", "2024-06-30",
        [("2024-02-01", "2024-06-30")],
        freq="1mo",
    )
    assert len(result) == 1
    assert result[0][0] == pd.Timestamp("2024-01-01")
    assert result[0][1] == pd.Timestamp("2024-01-31")


def test_subtract_middle_gap_1w():
    result = subtract_covered_intervals(
        "2024-01-01", "2024-01-31",
        [
            ("2024-01-01", "2024-01-05"),
            ("2024-01-22", "2024-01-31"),
        ],
        freq="1w",
    )
    assert len(result) == 1
    assert result[0][0] == pd.Timestamp("2024-01-08")
    assert result[0][1] == pd.Timestamp("2024-01-21")


def test_subtract_fully_covered_1w():
    result = subtract_covered_intervals(
        "2024-01-01", "2024-01-31",
        [("2024-01-01", "2024-01-31")],
        freq="1w",
    )
    assert result == []


def test_subtract_fully_covered_1mo():
    result = subtract_covered_intervals(
        "2024-01-01", "2024-06-30",
        [("2024-01-01", "2024-06-30")],
        freq="1mo",
    )
    assert result == []


def test_is_fully_covered_no_coverage():
    result = is_fully_covered_by_intervals(
        "2024-01-01", "2024-01-31", [], freq="1w"
    )
    assert result is False


def test_is_fully_covered_superset():
    result = is_fully_covered_by_intervals(
        "2024-01-01", "2024-01-31",
        [("2023-12-01", "2024-02-28")],
        freq="1w",
    )
    assert result is True


def test_is_fully_covered_1mo_partial():
    result = is_fully_covered_by_intervals(
        "2024-01-01", "2024-06-30",
        [("2024-01-01", "2024-01-31")],
        freq="1mo",
    )
    assert result is False


def test_is_fully_covered_1w_two_segments():
    result = is_fully_covered_by_intervals(
        "2024-01-01", "2024-01-31",
        [
            ("2024-01-01", "2024-01-05"),
            ("2024-01-08", "2024-01-31"),
        ],
        freq="1w",
    )
    assert result is True


def test_merge_intervals_skips_none():
    result = merge_intervals([
        ("2024-01-01", "2024-01-05"),
        (None, "2024-01-10"),
        ("2024-01-15", None),
    ], freq="1w")
    assert len(result) == 1

