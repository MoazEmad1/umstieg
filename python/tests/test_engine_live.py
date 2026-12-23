from datetime import date, timedelta

import polars as pl
import pytest
from test_transfers_build import DAY, add_snapshots, add_trip, at, seed

from umstieg.baselines import CONNECTION, HORIZONS, history_tables, with_history
from umstieg.decision import subset_view
from umstieg.engine.live import due, frame, history_for, link, read_inputs, view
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


def watch(conn, row: dict, walk=None) -> int:
    return conn.execute(
        "INSERT INTO engine.watch (a_route_id, a_stop_id, a_arr_plan,"
        " b_route_id, b_stop_id, b_dep_plan, b_last_stop_id, walk_seconds)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING watch_id",
        (
            row["a_route_id"],
            row["from_stop_id"],
            row["a_arr_plan"],
            row["b_route_id"],
            row["to_stop_id"],
            row["b_dep_plan"],
            row["b_last_stop_id"],
            walk,
        ),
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
        r["b_trip_id"]: watch(db, r)
        for r in rows.filter(pl.col("a_trip_id") == "A1").iter_rows(named=True)
    }
    link(db, list(ids.values()))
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
    w = watch(db, b1, walk=300)
    link(db, [w])

    row = view(frame(read_inputs(db, [w], b1["live_at_5"])), tables(rows)).row(0, named=True)

    assert row["min_transfer_time"] == 300
    assert row["listed_walk_5"] == 120
    assert row["slack"] == b1["slack"] + 120 - 300


def skip(conn, trip_id: str) -> None:
    conn.execute(
        "UPDATE rt_stop_time_latest SET schedule_relationship = 'SKIPPED' WHERE trip_id = %s",
        (trip_id,),
    )


def test_reads_values_that_first_appear_after_a_hundred_rows(scenario):
    db, rows, _ = scenario
    b1 = rows.filter(pl.col("b_trip_id") == "B1").row(0, named=True)
    nowhere = b1 | {"a_route_id": "nowhere", "b_route_id": "nowhere"}
    ids = [watch(db, nowhere) for _ in range(101)] + [watch(db, b1, walk=300)]
    db.execute(
        "INSERT INTO rt_trip_change (source, trip_id, service_date, fetched_at, snapshot_id,"
        " schedule_relationship) VALUES ('production', 'B1', %s, %s, 's', 'CANCELED')",
        (DAY, at("09:30")),
    )
    link(db, ids)

    last = read_inputs(db, ids, at("09:45")).row(-1, named=True)

    assert (last["b_off"], last["walk_seconds"]) == ("cancelled", 300)


def linked(conn, w: int) -> tuple:
    return conn.execute(
        "SELECT a_trip_id, b_trip_id FROM engine.watch WHERE watch_id = %s", (w,)
    ).fetchone()


def test_links_the_planned_trips(scenario):
    db, _, ids = scenario

    assert {b: linked(db, w) for b, w in ids.items()} == {b: ("A1", b) for b in ids}


def test_scores_from_the_plan_until_the_trip_is_in_the_feed(scenario):
    db, rows, _ = scenario
    b1 = rows.filter(pl.col("b_trip_id") == "B1").row(0, named=True)
    plan = b1["b_dep_plan"] + timedelta(minutes=1)
    w = watch(db, b1 | {"b_dep_plan": plan})
    link(db, [w])

    row = frame(read_inputs(db, [w], b1["live_at_5"])).row(0, named=True)
    assert linked(db, w) == ("A1", None)
    assert not row["b_from_feed_5"]
    assert row["forecast_gap_5"] == (plan - b1["a_fc_live_5"]).total_seconds()

    add_trip(db, "B1-late", b1["b_route_id"], [(b1["to_stop_id"], None, None, plan, 0)])
    link(db, [w])
    assert linked(db, w) == ("A1", "B1-late")


def test_links_a_trip_that_has_no_delay_yet(scenario):
    db, rows, _ = scenario
    b1 = rows.filter(pl.col("b_trip_id") == "B1").row(0, named=True)
    plan = b1["b_dep_plan"] + timedelta(minutes=1)
    add_trip(db, "B1-new", b1["b_route_id"], [(b1["to_stop_id"], None, None, plan, None)])
    w = watch(db, b1 | {"b_dep_plan": plan})

    link(db, [w])

    assert linked(db, w) == ("A1", "B1-new")


def test_prefers_the_copy_of_a_trip_that_has_a_delay(scenario):
    db, rows, _ = scenario
    b1 = rows.filter(pl.col("b_trip_id") == "B1").row(0, named=True)
    plan = b1["b_dep_plan"] + timedelta(minutes=1)
    for trip, delay in (("0-plan-only", None), ("1-live", 60)):
        add_trip(db, trip, b1["b_route_id"], [(b1["to_stop_id"], None, None, plan, delay)])
    w = watch(db, b1 | {"b_dep_plan": plan})

    link(db, [w])

    assert linked(db, w) == ("A1", "1-live")


def test_moves_to_a_copy_with_a_delay_and_stays_there(scenario):
    db, rows, _ = scenario
    b1 = rows.filter(pl.col("b_trip_id") == "B1").row(0, named=True)
    plan = b1["b_dep_plan"] + timedelta(minutes=1)
    stop = b1["to_stop_id"]
    add_trip(db, "0-plan-only", b1["b_route_id"], [(stop, None, None, plan, None)])
    w = watch(db, b1 | {"b_dep_plan": plan})
    link(db, [w])
    assert linked(db, w) == ("A1", "0-plan-only")

    add_trip(db, "1-live", b1["b_route_id"], [(stop, None, None, plan, 60)])
    link(db, [w])
    assert linked(db, w) == ("A1", "1-live")

    db.execute(
        "UPDATE rt_stop_time_latest SET departure_delay = NULL, departure_time = %s"
        " WHERE trip_id = '1-live'",
        (plan,),
    )
    link(db, [w])
    assert linked(db, w) == ("A1", "1-live")


def test_links_by_the_minute_because_the_feed_drops_the_seconds(scenario):
    db, rows, _ = scenario
    b1 = rows.filter(pl.col("b_trip_id") == "B1").row(0, named=True)
    w = watch(
        db,
        b1
        | {
            "a_arr_plan": b1["a_arr_plan"] + timedelta(seconds=24),
            "b_dep_plan": b1["b_dep_plan"] + timedelta(seconds=54),
        },
    )

    link(db, [w])

    assert linked(db, w) == ("A1", "B1")


def test_links_the_trip_that_goes_to_the_right_last_stop(scenario):
    db, rows, _ = scenario
    b1 = rows.filter(pl.col("b_trip_id") == "B1").row(0, named=True)
    plan = b1["b_dep_plan"] + timedelta(minutes=1)
    here = (b1["to_stop_id"], None, None, plan, 0)
    end = at("12:30")
    add_trip(db, "1-elsewhere", b1["b_route_id"], [here, ("elsewhere", end, 0, None, None)])
    add_trip(db, "2-right", b1["b_route_id"], [here, (b1["b_last_stop_id"], end, 0, None, None)])
    w = watch(db, b1 | {"b_dep_plan": plan})

    link(db, [w])

    assert linked(db, w) == ("A1", "2-right")


@pytest.mark.parametrize("off", ["cancelled", "skipped"])
def test_a_running_copy_beats_a_cancelled_one_and_that_beats_a_planned_one(scenario, off):
    db, rows, _ = scenario
    b1 = rows.filter(pl.col("b_trip_id") == "B1").row(0, named=True)
    plan = b1["b_dep_plan"] + timedelta(minutes=1)
    here = (b1["to_stop_id"], None, None, plan, None)
    add_trip(db, "0-plan-only", b1["b_route_id"], [here])
    w = watch(db, b1 | {"b_dep_plan": plan})
    link(db, [w])
    assert linked(db, w) == ("A1", "0-plan-only")

    add_trip(db, "1-off", b1["b_route_id"], [here], cancelled=off == "cancelled")
    if off == "skipped":
        skip(db, "1-off")
    link(db, [w])
    assert linked(db, w) == ("A1", "1-off")

    add_trip(db, "2-live", b1["b_route_id"], [(*here[:4], 60)])
    link(db, [w])
    assert linked(db, w) == ("A1", "2-live")


def test_leaves_a_trip_that_gets_cancelled_for_a_running_copy(scenario):
    db, rows, ids = scenario
    b1 = rows.filter(pl.col("b_trip_id") == "B1").row(0, named=True)
    db.execute("UPDATE rt_trip_latest SET schedule_relationship = 'CANCELED' WHERE trip_id = 'B1'")
    link(db, [ids["B1"]])
    assert linked(db, ids["B1"]) == ("A1", "B1")

    here = (b1["to_stop_id"], None, None, b1["b_dep_plan"], 0)
    end = (b1["b_last_stop_id"], at("12:30"), 0, None, None)
    add_trip(db, "B1-again", b1["b_route_id"], [here, end])
    link(db, [ids["B1"]])
    assert linked(db, ids["B1"]) == ("A1", "B1-again")


def test_history_for_skips_days_that_are_not_built(tmp_path):
    t = history_for(tmp_path, date(2026, 11, 25), 7)

    assert t["base_rate"] is None
    assert t["kind"].is_empty()
