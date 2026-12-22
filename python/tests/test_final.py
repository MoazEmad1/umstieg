from datetime import date

import polars as pl
from test_modes import with_modes
from test_walk import write_days

from umstieg.final import (
    LEVELS,
    checks_day,
    gap_table,
    largest_gap,
    main,
    report_days,
)


def test_an_hour_counts_as_a_gap_only_if_it_usually_has_rows():
    monday = date(2026, 12, 14)
    hours = pl.DataFrame({"hour": [7, 8], "rows": [400, 5000], "day": [monday, monday]})
    reference = pl.DataFrame(
        {
            "weekday": [0, 0, 0, 0],
            "hour": [3, 7, 8, 9],
            "reference": [100.0, 2000.0, 4000.0, 3000.0],
        }
    )

    out = gap_table(hours, reference).row(0, named=True)

    assert out["rows"] == 5400
    assert out["reference"] == 9100
    assert out["hours_below_half"] == 2


def test_checks_count_history_levels_and_rows_without_a_mode():
    frame = pl.DataFrame(
        {
            "history_level": [LEVELS[0], LEVELS[0], LEVELS[2], LEVELS[3]],
            "a_mode": ["Bus", None, "Tram", "Bus"],
            "b_mode": ["Bus", "Bus", None, "Bus"],
        }
    )
    manifest = {"stats": {"arrivals": 10, "arrivals_without_connection": 4}}

    out = checks_day(frame, date(2026, 12, 8), manifest)

    assert out["rows"] == 4
    assert out["no_mode"] == 2
    assert [out[level] for level in LEVELS] == [2, 0, 1, 1]
    assert out["arrivals_without_connection"] == 4


def test_the_largest_gap_ignores_small_groups():
    rel = pl.DataFrame(
        {"group": [0.1, 0.5, 0.9], "rows": [500, 20_000, 90_000], "gap": [-30.0, 2.5, -1.0]}
    )

    assert largest_gap(rel) == (2.5, 0.5)


def brier_row(model, day, sse, rows=1000):
    return {
        "model": model,
        "subset": "all",
        "walk": "listed",
        "day": day,
        "minutes": 5,
        "tenth": 9,
        "rows": rows,
        "sum_p": 900.0,
        "held": 900,
        "sse": sse,
    }


def test_the_timetable_split_compares_weekdays_only():
    days = {
        date(2026, 12, 11): (100.0, 90.0, 80.0),
        date(2026, 12, 12): (100.0, 99.0, 99.0),
        date(2026, 12, 14): (100.0, 80.0, 70.0),
    }
    rows = []
    for d, (feed, tab, model) in days.items():
        rows += [
            brier_row("feed", d, feed),
            brier_row("feed table", d, tab),
            brier_row("model", d, model),
        ]

    text = "\n".join(report_days(pl.DataFrame(rows), date(2026, 12, 13)))

    assert "weekday gain after minus before, 10.00 points" in text
    assert "over the feed table, 1.39 points" in text


def test_main_scores_feed_and_model_on_the_same_rows(tmp_path, capsys):
    train = tmp_path / "train"
    test = tmp_path / "test"
    train.mkdir()
    test.mkdir()
    write_days(train, date(2026, 11, 7), date(2026, 11, 24))
    write_days(test, date(2026, 11, 18), date(2026, 11, 26))
    with_modes(train)
    with_modes(test)
    out_table = tmp_path / "out" / "days.csv"

    main(
        [
            "2026-11-18",
            "2026-11-24",
            "2026-11-25..2026-11-26",
            "--change",
            "2026-11-26",
            "--reference",
            "2026-11-09..2026-11-15",
            "--train-rows",
            "600",
            "--draws",
            "50",
            "--data",
            str(train),
            "--test-data",
            str(test),
            "--days-table",
            str(out_table),
        ]
    )
    out = capsys.readouterr().out
    written = pl.read_csv(out_table, infer_schema_length=None)

    assert set(written["table"].unique()) >= {"brier", "decision", "hold", "checks", "gaps"}
    holds = written.filter((pl.col("table") == "hold") & (pl.col("subset") == "all"))
    assert holds.height == 2 * 3 * 4
    assert holds.group_by("day").agg(pl.col("rows").n_unique())["rows"].to_list() == [1, 1]
    brier = written.filter(pl.col("table") == "brier")
    per_model = brier.group_by("model", "subset", "walk", "minutes").agg(pl.col("rows").sum())
    paired = per_model.pivot(on="model", index=["subset", "walk", "minutes"], values="rows")
    assert (paired["feed"] == paired["model"]).all()
    assert (paired["feed table"] == paired["model"]).all()
    assert paired.height == 15
    for heading in (
        "Brier score at the live moment",
        "Largest reliability gap",
        "Per day, all rows",
        "Weekdays before and after the timetable change",
        "Rows per day against the same weekday",
        "Cost per 1000 connections on all rows",
        "Cost per 1000, model minus buffered feed, all rows",
        "Brier score: yes/no feed, feed table and model",
        "Cost per 1000: buffered feed, feed table and model",
        "Cost per 1000, one alert: buffered feed, feed table and model",
        "Rule fixed before this run: two in a row, early if sure",
    ):
        assert heading in out
    assert "Chosen rule" not in out
