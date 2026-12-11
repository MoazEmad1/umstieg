from datetime import date

import polars as pl
import pytest
from test_model import write_days

from umstieg.model import sample_fraction, split_day, with_history
from umstieg.weekend import MIDDLE, agreement, gap, main, unsampled


def tenths(rows):
    return pl.DataFrame(rows, schema=["tenth", "rows", "sum_p", "held"], orient="row")


def test_middle_gap_uses_only_the_middle():
    frame = tenths(
        [(0, 100, 5.0, 50), (4, 100, 45.0, 40), (6, 100, 65.0, 70), (9, 700, 680.0, 690)]
    )

    assert gap(frame, MIDDLE) == pytest.approx((110 - 110) / 200)
    assert gap(frame) == pytest.approx((850 - 795) / 1000)


def test_agreement_counts_signs_and_correlates():
    rows = [
        {"middle_gap": 2.0, "day_offset": 0.5},
        {"middle_gap": -4.0, "day_offset": -1.0},
        {"middle_gap": 1.0, "day_offset": -0.1},
    ]

    same, corr = agreement(rows)

    assert same == 2
    assert corr > 0.9


def test_unsampled_rows_never_include_sampled_ones(tmp_path):
    write_days(tmp_path, date(2026, 11, 11), date(2026, 11, 19))
    days = [date(2026, 11, 18), date(2026, 11, 19)]
    fraction = sample_fraction(tmp_path, days, 150)

    for i, (d, rest) in enumerate(unsampled(tmp_path, days, 7, fraction, 0)):
        full = with_history(tmp_path, d, 7)
        sampled = split_day(full, fraction, i)[0]
        both = pl.concat([rest, sampled]).sort(full.columns)
        assert rest.height + sampled.height == full.height
        assert both.equals(full.sort(full.columns))


def test_main_writes_both_models_and_both_row_sets(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    write_days(data, date(2026, 11, 7), date(2026, 11, 23), rows_per_day=300)
    out_table = tmp_path / "out" / "days.csv"

    main(
        [
            "2026-11-18",
            "2026-11-20",
            "2026-11-14",
            "2026-11-20",
            "2026-11-21",
            "2026-11-22",
            "--train-rows",
            "600",
            "--draws",
            "50",
            "--data",
            str(data),
            "--days-table",
            str(out_table),
        ]
    )
    out = capsys.readouterr().out
    written = pl.read_csv(out_table)

    assert set(written["model"]) == {"one_weekend", "two_weekends"}
    unsampled_rows = written.filter(pl.col("set") == "unsampled")
    assert set(unsampled_rows["model"]) == {"one_weekend"}
    test_rows = written.filter((pl.col("set") == "test") & (pl.col("minutes") == 5))
    assert test_rows["rows"].sum() == 2 * 2 * 300
    assert "Weekend ratio, two weekends over one" in out
    assert "Reliability by type of day, two_weekends at 20 minutes" in out
