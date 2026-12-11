import random
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest
from test_model import row

from umstieg.sharpness import (
    block_of,
    calibration_fit,
    ceiling,
    main,
    missed,
    references,
    unit_stats,
    within_day,
)


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


def test_calibration_fit_recovers_a_known_slope():
    rng = np.random.default_rng(0)
    x = rng.normal(0, 1.5, 200_000)
    held = rng.random(x.size) < sigmoid(0.3 + 1.4 * x)

    a, b = calibration_fit(sigmoid(x), held)

    assert a == pytest.approx(0.3, abs=0.03)
    assert b == pytest.approx(1.4, abs=0.03)


def test_slope_ignores_rows_outside_the_middle():
    rng = np.random.default_rng(1)
    x = rng.normal(0, 1, 50_000)
    p = sigmoid(x)
    held = rng.random(x.size) < p
    extreme = np.full(5_000, 0.99)
    p_all = np.concatenate([p[(p >= 0.05) & (p <= 0.95)], extreme])
    held_all = np.concatenate([held[(p >= 0.05) & (p <= 0.95)], np.zeros(5_000, dtype=bool)])
    miss = np.zeros(p_all.size, dtype=bool)

    stats = unit_stats(p_all, held_all, miss)

    assert stats["slope_rows"] == p_all.size - 5_000
    assert stats["slope"] == pytest.approx(1.0, abs=0.05)


def test_miss_counts_a_minute_or_more_either_way():
    frame = pl.DataFrame(
        {"actual_gap": [300, 300, 300, 300], "forecast_gap_5": [241, 240, 360, 359]}
    )

    assert frame.select(missed(5)).to_series().to_list() == [False, True, True, False]


def test_blocks_follow_local_hours():
    frame = pl.DataFrame({"hour": [4, 5, 9, 10, 19, 20, 23, 0]})

    assert frame.select(block_of(pl.col("hour"))).to_series().to_list() == [
        None,
        "05-09",
        "05-09",
        "10-14",
        "15-19",
        "20-23",
        "20-23",
        None,
    ]


def test_within_day_subtracts_each_day_mean():
    blocks = pl.DataFrame(
        {
            "day": [1, 1, 2, 2],
            "minutes": [5, 5, 5, 5],
            "miss_share": [0.1, 0.3, 0.2, 0.2],
            "rel_miss": [0.0, 0.2, 0.1, 0.1],
            "slope": [1.2, 1.0, 0.9, 1.1],
        }
    )

    out = within_day(blocks)

    assert out["miss_within"].to_list() == pytest.approx([-0.1, 0.1, 0.0, 0.0])
    assert out["rel_within"].to_list() == pytest.approx([-0.1, 0.1, 0.0, 0.0])
    assert out["slope_within"].to_list() == pytest.approx([0.1, -0.1, -0.1, 0.1])


def test_ceiling_improves_a_too_cautious_prediction():
    rng = np.random.default_rng(2)
    x = rng.normal(0, 1.5, 100_000)
    held = rng.random(x.size) < sigmoid(1.6 * x)

    model, fixed = ceiling(sigmoid(x), held)

    assert fixed < model


def write_days(path, first, last, rows_per_day=300):
    rng = random.Random(3)
    day = first
    while day <= last:
        rows = []
        for i in range(rows_per_day):
            gap = rng.randint(-200, 700)
            actual = gap + rng.choice([-120, -60, 0, 0, 0, 60])
            r = row(actual >= 180, gap, route=f"A{i % 3}", a_mode=rng.choice(["Bus", "S-Bahn"]))
            r["actual_gap"] = actual
            r["hour"] = [6, 12, 17, 21][i % 4]
            rows.append(r)
        pl.DataFrame(rows).write_parquet(path / f"{day.isoformat()}.parquet")
        day += timedelta(days=1)


def test_references_are_miss_shares_by_type_of_day_and_block(tmp_path):
    write_days(tmp_path, date(2026, 11, 20), date(2026, 11, 22))

    ref = references(tmp_path, [date(2026, 11, 20), date(2026, 11, 21)])
    raw = pl.read_parquet(tmp_path / "2026-11-21.parquet")
    expected = ((raw["actual_gap"] - raw["forecast_gap_5"]).abs() >= 60).mean()

    saturday = ref.filter(
        (pl.col("day_type") == "saturday") & (pl.col("block") == "all") & (pl.col("minutes") == 5)
    )
    assert saturday["ref_miss"].item() == pytest.approx(expected)
    assert set(ref["day_type"]) == {"weekday", "saturday"}
    assert ref.filter(pl.col("block") != "all")["block"].n_unique() == 4


def test_main_writes_days_and_blocks(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    write_days(data, date(2026, 11, 7), date(2026, 11, 26))
    out_units = tmp_path / "out" / "units.csv"

    main(
        [
            "2026-11-18",
            "2026-11-24",
            "2026-11-14..2026-11-15",
            "2026-11-25",
            "--train-rows",
            "600",
            "--data",
            str(data),
            "--units",
            str(out_units),
        ]
    )
    out = capsys.readouterr().out
    written = pl.read_csv(out_units)

    assert written["day"].n_unique() == 3
    assert written.height == 3 * 3 * 5
    days = written.filter((pl.col("block") == "all") & (pl.col("minutes") == 5))
    assert days["rows"].sum() == 3 * 300
    assert days["rel_miss"].null_count() == 0
    assert "Spearman, miss share and slope, weekdays" in out
    assert "Blocks at 20 minutes" in out
