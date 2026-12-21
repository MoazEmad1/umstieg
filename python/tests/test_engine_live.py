from datetime import date, timedelta

import polars as pl
import pytest
from test_transfers_build import DAY, X, add_snapshots, seed

from umstieg.baselines import CONNECTION, HORIZONS, history_tables, with_history
from umstieg.decision import subset_view
from umstieg.engine.live import due, frame, history_for, read_inputs, view
from umstieg.live import live_view
from umstieg.model import features
from umstieg.transfers import build_day
from umstieg.walk import EXTRA

SAME = [
    *CONNECTION,
    "a_mode",
    "b_mode",
    "slack",
    "min_transfer_time",
    "walk_from_timetable",
    "hour",
    "day_type",
]


def values(f: pl.DataFrame) -> list:
    return [
        tuple(float(v) if isinstance(v, bool | int | float) else v for v in row) for row in f.rows()
    ]


def watch(conn, a_trip, b_trip, from_stop, to_stop, walk=None) -> int:
    return conn.execute(
        "INSERT INTO engine.watch (a_trip_id, a_service_date, a_stop_key_from_id, a_stop_key,"
        " b_trip_id, b_service_date, b_stop_key_from_id, b_stop_key, walk_seconds)"
        " VALUES (%s, %s, true, %s, %s, %s, true, %s, %s) RETURNING watch_id",
        (a_trip, DAY, from_stop, b_trip, DAY, to_stop, walk),
    ).fetchone()[0]


def dataset(conn) -> pl.DataFrame:
    df, _ = build_day(conn, DAY)
    return df.with_columns(day=pl.lit(DAY), day_type=pl.lit("weekday"))


def tables(rows: pl.DataFrame) -> dict:
    return history_tables(rows.with_columns(day=pl.lit(DAY - timedelta(days=1))), DAY)


@pytest.fixture
def scenario(db):
    seed(db)
    add_snapshots(db, "09:00", "10:30")
    rows = dataset(db)
    ids = {
        r["b_trip_id"]: watch(
            db, r["a_trip_id"], r["b_trip_id"], r["from_stop_id"], r["to_stop_id"]
        )
        for r in rows.filter(pl.col("a_trip_id") == "A1").iter_rows(named=True)
    }
    return db, rows, ids


def test_each_moment_comes_due_at_the_datasets_live_moment(scenario):
    db, rows, ids = scenario

    for r in rows.filter(pl.col("a_trip_id") == "A1").iter_rows(named=True):
        w = ids[r["b_trip_id"]]
        for h in HORIZONS:
            t = r[f"live_at_{h}"]
            before = read_inputs(db, [w], t - timedelta(minutes=1))
            now = read_inputs(db, [w], t)
            assert (w, h) not in due(before, t - timedelta(minutes=1), set())
            assert (w, h) in due(now, t, set())
            assert (w, h) not in due(now, t, {(w, h)})


def test_inputs_at_the_live_moment_equal_the_dataset_row(scenario):
    db, rows, ids = scenario
    history = tables(rows)
    live = live_view(rows)

    for r in live.filter(pl.col("a_trip_id") == "A1").iter_rows(named=True):
        w = ids[r["b_trip_id"]]
        for h in HORIZONS:
            engine = frame(read_inputs(db, [w], r[f"live_at_{h}"])).row(0, named=True)
            for column in SAME:
                assert engine[column] == r[column], (r["b_trip_id"], h, column)
            assert engine[f"forecast_gap_{h}"] == r[f"forecast_gap_{h}"]
            assert engine[f"a_from_feed_{h}"] == r[f"a_from_feed_{h}"]
            assert engine[f"b_from_feed_{h}"] == r[f"b_from_feed_{h}"]

            mine = features(view(frame(read_inputs(db, [w], r[f"live_at_{h}"])), history), h, EXTRA)
            one = live.filter(
                (pl.col("a_trip_id") == "A1") & (pl.col("b_trip_id") == r["b_trip_id"])
            )
            theirs = features(subset_view(with_history(one, history), "all"), h, EXTRA)
            assert mine.columns == theirs.columns
            assert values(mine) == values(theirs), (r["b_trip_id"], h)


def test_a_rider_walk_replaces_the_listed_one(scenario):
    db, rows, ids = scenario
    b1 = rows.filter(pl.col("b_trip_id") == "B1").row(0, named=True)
    w = watch(db, "A1", "B1", X, b1["to_stop_id"], walk=300)

    row = view(frame(read_inputs(db, [w], b1["live_at_5"])), tables(rows)).row(0, named=True)

    assert row["min_transfer_time"] == 300
    assert row["listed_walk_5"] == 120
    assert row["slack"] == b1["slack"] + 120 - 300


def test_history_for_skips_days_that_are_not_built(tmp_path):
    t = history_for(tmp_path, date(2026, 11, 25), 7)

    assert t["base_rate"] is None
    assert t["kind"].is_empty()
