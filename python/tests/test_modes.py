from datetime import date

import polars as pl
from test_live import live_row
from test_walk import write_days

from umstieg.live import all_live
from umstieg.modes import is_rail, main, pair_label, training_frames


def with_modes(path):
    for file in sorted(path.glob("*.parquet")):
        frame = pl.read_parquet(file)
        modes = ["Bus", "S-Bahn", "U-Bahn"]
        b_mode = [modes[i % 3] for i in range(frame.height)]
        a_mode = [modes[(i // 3) % 3] for i in range(frame.height)]
        frame.with_columns(a_mode=pl.Series(a_mode), b_mode=pl.Series(b_mode)).write_parquet(file)


def test_rail_means_s_bahn_or_u_bahn_on_both_sides():
    pairs = [
        ("S-Bahn", "U-Bahn"),
        ("U-Bahn", "U-Bahn"),
        ("S-Bahn", "Bus"),
        ("Tram", "S-Bahn"),
        ("Regional", "S-Bahn"),
        (None, "S-Bahn"),
    ]
    rows = []
    for a, b in pairs:
        r = live_row(True, 300, 300)
        r["a_mode"], r["b_mode"] = a, b
        rows.append(r)
    frame = pl.DataFrame(rows)

    out = frame.select(rail=is_rail(), pair=pair_label())

    assert out["rail"].to_list() == [True, True, False, False, False, False]
    assert out["pair"].to_list()[-1] == "none to S-Bahn"
    assert out["pair"].to_list()[0] == "S-Bahn to U-Bahn"


def test_the_small_rail_model_gets_exactly_the_rail_rows_of_the_walk_sample(tmp_path):
    write_days(tmp_path, date(2026, 11, 7), date(2026, 11, 24))
    with_modes(tmp_path)
    days = [date(2026, 11, d) for d in range(18, 25)]

    frames, pairs = training_frames(tmp_path, days, 7, 600, 0)

    walk, rail, small = frames["walk"], frames["rail"], frames["small_rail"]
    assert walk.height < 7 * 300
    assert small.equals(walk.filter(is_rail()))
    assert small["a_mode"].is_in(["S-Bahn", "U-Bahn"]).all()
    assert small["b_mode"].is_in(["S-Bahn", "U-Bahn"]).all()
    every = pl.concat([all_live(pl.read_parquet(tmp_path / f"{d}.parquet")) for d in days])
    assert rail.height == every.filter(is_rail()).height
    assert small.height < rail.height
    assert pairs["rows"].sum() == every.height
    assert set(pairs["pair"]) == set(every.select(pair=pair_label())["pair"])


def test_main_scores_every_pair_and_rail_on_the_same_rows(tmp_path, capsys):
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
    written = pl.read_csv(out_table, schema_overrides={"walk": pl.String})
    five = written.filter(pl.col("minutes") == 5)

    for model in ("feed", "walk"):
        listed = five.filter((pl.col("model") == model) & (pl.col("walk") == "listed"))
        assert listed.filter(pl.col("pair") == "all")["rows"].sum() == 3 * 294
        assert listed.filter(pl.col("pair") != "all")["rows"].sum() == 3 * 294
    rail_pairs = ["S-Bahn to S-Bahn", "S-Bahn to U-Bahn", "U-Bahn to S-Bahn", "U-Bahn to U-Bahn"]
    rail_rows = five.filter(
        (pl.col("model") == "feed")
        & (pl.col("walk") == "listed")
        & pl.col("pair").is_in(rail_pairs)
    )["rows"].sum()
    for model in ("feed", "walk", "rail", "small_rail"):
        for walk in ("120", "180", "300"):
            picked = five.filter(
                (pl.col("model") == model) & (pl.col("walk") == walk) & (pl.col("pair") == "rail")
            )
            assert picked["rows"].sum() == rail_rows
    assert written.filter(pl.col("model").is_in(["rail", "small_rail"]))[
        "pair"
    ].unique().to_list() == ["rail"]
    assert "walk model minus small rail model" in out
    assert "Rail: reliability, rail model at 180 seconds, 20 minutes" in out
    assert "Per mode pair with at least 10000 test rows" in out
