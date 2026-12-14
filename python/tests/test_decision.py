from datetime import date

import numpy as np
import polars as pl
from test_modes import with_modes
from test_walk import write_days

from umstieg.decision import (
    best_margin,
    counts_below,
    first_warning,
    main,
    matched_bin,
    taken_back,
)


def test_a_dearer_miss_buys_a_bigger_buffer():
    counts = pl.DataFrame(
        {
            "d": [-60, 0, 30, 60, 300],
            "rows": [100, 100, 100, 100, 100],
            "missed": [80, 30, 20, 12, 1],
        }
    )

    assert best_margin(counts, 1) == -45
    assert best_margin(counts, 9) == 75


def test_counts_below_splits_misses_into_caught_and_false_comfort():
    hist = pl.DataFrame(
        {"bin": [10, 4000, 6000, 9999], "rows": [5, 10, 20, 65], "missed": [5, 6, 4, 1]}
    )

    c = counts_below(hist, "bin", 5000)

    assert c == {
        "rows": 100,
        "warned": 15,
        "missed": 16,
        "caught": 11,
        "false_alarm": 4,
        "false_comfort": 5,
    }


def test_the_matched_cut_off_warns_the_same_share():
    hist = pl.DataFrame(
        {"bin": [100, 2000, 7000, 9999], "rows": [10, 10, 30, 50], "missed": [0] * 4}
    )

    b = matched_bin(hist, 0.2)

    assert 2000 < b <= 7000
    assert counts_below(hist, "bin", b)["warned"] == 20
    assert matched_bin(hist, 0.0) <= 100


def test_minutes_of_warning_come_from_the_first_moment_that_warns():
    misses = pl.DataFrame(
        {
            "lead_20": [1300, 1250, 1200],
            "lead_10": [640, 620, 600],
            "lead_5": [310, 300, 290],
        }
    )
    warned = {
        20: np.array([True, False, False]),
        10: np.array([True, False, False]),
        5: np.array([True, True, False]),
    }

    assert first_warning(misses, warned).tolist() == [1300, 300, 0]


def test_a_warning_counts_as_taken_back_when_the_next_moment_drops_it():
    rows = pl.DataFrame(
        {
            "d_20": [-10, -10, 50, -10],
            "d_10": [-10, 20, -5, 20],
            "d_5": [20, 20, -5, -10],
            "p_20": [0.1] * 4,
            "p_10": [0.1] * 4,
            "p_5": [0.1] * 4,
        }
    )
    margins = {("all", 3, h): 0 for h in (5, 10, 20)}

    out = taken_back(rows, margins, "all").filter(pl.col("method") == "feed")

    first = out.filter(pl.col("step") == "20 to 10").row(0, named=True)
    second = out.filter(pl.col("step") == "10 to 5").row(0, named=True)
    assert (first["warned"], first["taken_back"]) == (3, 2)
    assert (second["warned"], second["taken_back"]) == (2, 1)


def test_main_counts_every_test_row_once_per_method(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    write_days(data, date(2026, 11, 7), date(2026, 11, 26))
    with_modes(data)
    out_table = tmp_path / "out" / "days.csv"

    main(
        [
            "2026-11-18",
            "2026-11-24",
            "2026-11-14..2026-11-15",
            "2026-11-25",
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
    written = pl.read_csv(out_table, infer_schema_length=None)

    rows = written.filter(
        (pl.col("table") == "decision")
        & (pl.col("subset") == "all")
        & (pl.col("measure") == "rows")
        & (pl.col("minutes").cast(pl.String) == "5")
    )
    per_method = rows.group_by("method").agg(pl.col("value").sum())
    assert per_method["value"].to_list() == [3 * 294] * per_method.height
    assert per_method.height == 8

    decision = written.filter(pl.col("table") == "decision").pivot(
        on="measure", index=["subset", "minutes", "method", "day"], values="value"
    )
    assert (decision["caught"] + decision["false_comfort"] == decision["missed"]).all()
    assert (decision["caught"] + decision["false_alarm"] == decision["warned"]).all()

    warning = written.filter(pl.col("table") == "warning").pivot(
        on="measure", index=["subset", "method", "day"], values="value"
    )
    assert (warning["warning_seconds"] <= warning["misses"] * 3600).all()
    assert set(warning["method"]) == {"feed", "model matched"}
    assert "Buffer for the feed in seconds" in out
    assert "Cost per 1000 connections on rail rows" in out
    assert "Minutes of warning per missed connection" in out
    assert "Warnings taken back at the next moment" in out
