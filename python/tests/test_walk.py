import random
from datetime import UTC, date, datetime, timedelta

import polars as pl
from test_live import live_row
from test_model import scored_frame

from umstieg.model import features
from umstieg.walk import DRAWN, EXTRA, at_walk, drawn, main, walk_expr


def walk_row(actual_gap, gap=250, slack=150, listed=180):
    r = live_row(actual_gap >= listed, gap, gap)
    r["slack"] = slack
    r["min_transfer_time"] = listed
    r["actual_gap"] = actual_gap
    return r


def test_a_longer_walk_moves_the_label_the_slacks_and_the_feed():
    frame = scored_frame([walk_row(200)])

    out = at_walk(frame, walk_expr(300)).row(0, named=True)
    x = features(at_walk(frame, walk_expr(300)), 5, EXTRA).row(0, named=True)

    assert out["held"] is False
    assert out["min_transfer_time"] == 300
    assert out["slack"] == 30
    assert out["feed_5"] == 0.0
    assert x["forecast_slack"] == -50
    assert x["listed_walk"] == 180


def test_a_shorter_walk_can_turn_a_missed_connection_into_a_held_one():
    frame = scored_frame([walk_row(150)])

    out = at_walk(frame, walk_expr(120)).row(0, named=True)

    assert frame["held"][0] is False
    assert out["held"] is True
    assert out["slack"] == 210
    assert out["feed_5"] == 1.0


def test_the_listed_walk_gives_back_the_stored_label_and_the_old_inputs():
    rows = [walk_row(a, gap=g, listed=w) for a, g, w in [(100, 300, 120), (200, 150, 180)]]
    frame = scored_frame(rows)

    out = at_walk(frame, walk_expr("listed"))

    assert out["held"].to_list() == frame["held"].to_list()
    for h in (5, 10, 20):
        assert features(out, h).equals(features(frame, h))
        walk_inputs = features(out, h, EXTRA)
        assert walk_inputs.drop("listed_walk").equals(features(frame, h))
        assert walk_inputs["listed_walk"].to_list() == [120, 180]


def test_each_training_row_gets_its_own_drawn_walk():
    frame = scored_frame([walk_row(a) for a in range(0, 500, 5)] * 20)

    first = drawn(frame, 0)
    again = drawn(frame, 0)
    other = drawn(frame, 1)

    assert set(first["min_transfer_time"].unique()) == set(DRAWN)
    assert first.equals(again)
    assert not first["min_transfer_time"].equals(other["min_transfer_time"])
    assert (first["held"] == (first["actual_gap"] >= first["min_transfer_time"])).all()
    assert (first["slack"] == 150 + 180 - first["min_transfer_time"]).all()


def write_days(path, first, last, rows_per_day=300):
    rng = random.Random(11)
    day = first
    while day <= last:
        rows = []
        base = datetime(day.year, day.month, day.day, 5, 0, tzinfo=UTC)
        for i in range(rows_per_day):
            listed = rng.choice([120, 180])
            slack = rng.randint(0, 600)
            gap = listed + slack + rng.choice([-180, -60, 0, 0, 60])
            actual = gap + rng.choice([-120, -60, 0, 0, 0, 60])
            r = live_row(
                actual >= listed,
                gap,
                gap + rng.choice([-60, 0, 60]),
                lead=rng.choice([240, 300, 360]),
                ok=i % 50 != 0,
            )
            r.pop("route", None)
            r["slack"] = slack
            r["min_transfer_time"] = listed
            r["walk_from_timetable"] = listed == 120
            r["actual_gap"] = actual
            r["a_route_id"] = f"A{i % 3}"
            r["a_mode"] = rng.choice(["Bus", "S-Bahn"])
            r["hour"] = (base + timedelta(minutes=3 * i)).hour
            rows.append(r)
        pl.DataFrame(rows).write_parquet(path / f"{day.isoformat()}.parquet")
        day += timedelta(days=1)


def test_main_scores_every_model_at_every_walk_on_the_same_rows(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    write_days(data, date(2026, 11, 7), date(2026, 11, 26))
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
    every = written.filter((pl.col("subset") == "all") & (pl.col("minutes") == 5))

    for walk in ("listed", "120", "180", "300"):
        for model in ("feed", "fixed", "walk") + (() if walk == "listed" else ("per_w",)):
            picked = every.filter((pl.col("model") == model) & (pl.col("walk") == walk))
            assert picked["rows"].sum() == 3 * 294
    assert every.filter((pl.col("model") == "per_w") & (pl.col("walk") == "listed")).is_empty()
    short = written.filter((pl.col("subset") == "short") & (pl.col("walk") == "listed"))
    assert short.is_empty()
    assert written.filter(pl.col("subset") == "short").height > 0
    header = next(line for line in out.splitlines() if "rider_walk" in line and "per_w" in line)
    assert [c.strip() for c in header.strip("│ ").split("┆")] == [
        "minutes",
        "rider_walk",
        "feed",
        "fixed",
        "walk",
        "per_w",
    ]
    assert "walk model minus per-w" in out
    assert "Reliability over all test days, walk at walk 300, 5 minutes" in out
