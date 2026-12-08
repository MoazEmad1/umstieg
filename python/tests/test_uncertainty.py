from datetime import date

import numpy as np
import polars as pl
import pytest
from test_model import write_days

from umstieg.uncertainty import aggregate, brier_diff, draws, gap, interval, main, one_day


def days_table(rows):
    return pl.DataFrame(
        rows,
        schema=["seed", "day", "model", "minutes", "tenth", "rows", "sum_p", "held", "sse"],
        orient="row",
    )


def test_aggregate_sums_per_tenth():
    held = np.array([True, False, True, True])
    p = np.array([0.45, 0.41, 0.95, 1.0])

    out = aggregate(held, p).to_dicts()

    assert [r["tenth"] for r in out] == [4, 9]
    assert out[0]["rows"] == 2
    assert out[0]["held"] == 1
    assert out[0]["sum_p"] == pytest.approx(0.86)
    assert out[0]["sse"] == pytest.approx(0.55**2 + 0.41**2)
    assert out[1]["sse"] == pytest.approx(0.05**2)


def test_a_day_drawn_twice_counts_twice():
    table = days_table(
        [
            (0, date(2026, 11, 25), "feed", 5, 9, 100, 90.0, 90, 10.0),
            (0, date(2026, 11, 26), "feed", 5, 9, 300, 270.0, 270, 6.0),
            (0, date(2026, 11, 25), "model", 5, 9, 100, 90.0, 90, 4.0),
            (0, date(2026, 11, 26), "model", 5, 9, 300, 270.0, 270, 3.0),
        ]
    )
    s = np.array([0, 0])
    d = np.array([[0, 0], [0, 1]])

    out = brier_diff(table, ("feed", 5), ("model", 5), s, d)

    assert out == pytest.approx([12.0 / 200, 9.0 / 400])


def test_difference_positive_every_day_has_interval_above_zero():
    rows = []
    for seed in range(3):
        for i in range(7):
            day = date(2026, 11, 25 + i) if i < 6 else date(2026, 12, 1)
            n = 1000 + 100 * i
            rows.append((seed, day, "feed", 5, 9, n, 0.0, 0, 0.07 * n + i))
            rows.append((seed, day, "model", 5, 9, n, 0.0, 0, 0.05 * n + seed))
    table = days_table(rows)
    s, d = draws(3, 7, 2000, 0)

    low, high = interval(brier_diff(table, ("feed", 5), ("model", 5), s, d))

    assert 0 < low < high


def test_gap_uses_only_the_chosen_tenth():
    table = days_table(
        [
            (0, date(2026, 11, 25), "model", 5, 4, 100, 45.0, 50, 0.0),
            (0, date(2026, 11, 25), "model", 5, 9, 900, 880.0, 850, 0.0),
        ]
    )

    assert gap(table, ("model", 5), *one_day(0, 0))[0] == pytest.approx(0.05)


def test_main_writes_the_table_and_reports(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    write_days(data, date(2026, 11, 11), date(2026, 11, 21))
    out_table = tmp_path / "out" / "days.csv"

    main(
        [
            "2026-11-18",
            "2026-11-19",
            "2026-11-20",
            "2026-11-21",
            "--train-rows",
            "300",
            "--seeds",
            "2",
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

    assert set(written["seed"]) == {0, 1}
    assert set(written["model"]) == {"model", "free", "constrained", "feed", "history"}
    assert written.filter(pl.col("seed") == 0)["rows"].sum() == 2 * 200 * 3 * 5
    assert "feed at 5 minus model at 20" in out
    assert "Gap in the 0.4 group at 5 minutes per day, seed 0" in out
