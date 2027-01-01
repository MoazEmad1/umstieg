from datetime import timedelta

import numpy as np
import polars as pl
import pytest
from test_engine_live import dataset, watch
from test_transfers_build import DAY, add_snapshots, at, seed

from umstieg.baselines import HORIZONS
from umstieg.engine.run import ORDER, Engine, decided_at
from umstieg.hold import alert_moment

P = {
    "B1": {20: 0.6, 10: 0.6, 5: 0.9},
    "B3": {20: 0.4, 10: 0.9, 5: 0.9},
    "E2": {20: 0.6, 10: 0.8, 5: 0.7},
}


def test_the_engine_rule_matches_the_rule_scored_in_0022():
    rng = np.random.default_rng(0)
    p = {h: rng.uniform(0.2, 1.0, 5000) for h in HORIZONS}
    w = {h: p[h] < 0.75 for h in HORIZONS} | {"sure": p[20] < 0.5}
    expected = alert_moment(w, "two in a row, early if sure")

    got = []
    for i in range(5000):
        seen, at_ = {}, 0
        for h in ORDER:
            seen[h] = p[h][i]
            decision = decided_at(seen, h)
            if decision and not at_:
                at_ = decision[0]
        got.append(at_)

    assert got == expected.tolist()


@pytest.fixture
def engine(db, tmp_path):
    seed(db)
    add_snapshots(db, "09:00", "11:15")
    rows = dataset(db)
    a1 = rows.filter(pl.col("a_trip_id") == "A1")
    ids = {r["b_trip_id"]: watch(db, r) for r in a1.iter_rows(named=True)}
    by_id = {v: k for k, v in ids.items()}

    def scorer(saved, part, h):
        return np.array([P[by_id[w]][h] for w in part["watch_id"]])

    saved = {"facts": {"commit": "test"}}
    return Engine(db, saved, tmp_path, scorer=scorer), db, a1, ids


def table(db, sql):
    cur = db.execute(sql)
    return pl.DataFrame(cur.fetchall(), schema=[c.name for c in cur.description], orient="row")


def test_scores_each_moment_once_at_the_live_moment(engine):
    eng, db, a1, ids = engine

    assert eng.run_once() == 136

    scores = table(db, "SELECT watch_id, minutes, fetched_at FROM engine.score")
    assert scores.height == 3 * len(ids)
    for r in a1.iter_rows(named=True):
        mine = scores.filter(pl.col("watch_id") == ids[r["b_trip_id"]])
        for h in HORIZONS:
            assert mine.filter(pl.col("minutes") == h)["fetched_at"][0] == r[f"live_at_{h}"]


def test_alerts_once_by_the_chosen_rule_and_fills_the_outbox(engine):
    eng, db, _, ids = engine
    eng.run_once()

    alerts = dict(table(db, "SELECT watch_id, minutes FROM engine.alert").iter_rows())
    assert alerts == {ids["B1"]: 10, ids["B3"]: 20, ids["E2"]: 5}
    outbox = table(db, "SELECT watch_id, payload FROM engine.outbox")
    assert sorted(outbox["watch_id"]) == sorted(alerts)
    assert {p["rule"] for p in outbox["payload"]} == {"two in a row", "sure at 20", "at 5"}


def test_settles_each_watch_with_the_datasets_label(engine):
    eng, db, a1, ids = engine
    eng.run_once()

    held = dict(table(db, "SELECT watch_id, held FROM engine.outcome").iter_rows())
    for r in a1.iter_rows(named=True):
        assert held[ids[r["b_trip_id"]]] == r["held"]
    assert table(db, "SELECT count(*) AS n FROM engine.watch WHERE done_at IS NULL")["n"][0] == 0
    progress = table(db, "SELECT fetched_at FROM engine.progress")["fetched_at"][0]
    assert progress == at("11:15")


def test_a_time_corrected_within_an_hour_still_counts(engine):
    eng, db, _, ids = engine
    db.execute("DELETE FROM rt_snapshot WHERE fetched_at > %s", (at("11:07"),))
    db.execute(
        "DELETE FROM rt_snapshot_written WHERE snapshot_id::timestamptz > %s", (at("11:07"),)
    )
    eng.run_once()
    closed = {r[0] for r in db.execute("SELECT watch_id FROM engine.outcome").fetchall()}
    assert ids["B1"] in closed and ids["B3"] not in closed

    db.execute(
        "UPDATE rt_stop_time_latest SET departure_time = %s, departure_delay = -480"
        " WHERE trip_id = 'B3' AND stop_sequence = 2",
        (at("10:00"),),
    )
    add_snapshots(db, "11:08", "11:15")
    eng.run_once()

    held = db.execute("SELECT held FROM engine.outcome WHERE watch_id = %s", (ids["B3"],))
    assert held.fetchone() == (False,)


def test_a_departure_without_a_delay_leaves_the_outcome_open(engine):
    eng, db, a1, ids = engine
    db.execute("UPDATE rt_stop_time_latest SET departure_delay = NULL WHERE trip_id = 'B1'")
    eng.run_once()

    out = table(db, "SELECT watch_id, a_arr, b_dep, held FROM engine.outcome")
    b1 = out.filter(pl.col("watch_id") == ids["B1"]).row(0, named=True)
    assert b1["a_arr"] is not None
    assert (b1["b_dep"], b1["held"]) == (None, None)
    assert out.filter(pl.col("watch_id") != ids["B1"])["held"].null_count() == 0


def relate(db, trip_id, when, value):
    db.execute(
        "INSERT INTO rt_trip_change (source, trip_id, service_date, fetched_at, snapshot_id,"
        " schedule_relationship) VALUES ('production', %s, %s, %s, 's', %s)",
        (trip_id, DAY, when, value),
    )
    db.execute(
        "UPDATE rt_trip_latest SET schedule_relationship = %s WHERE trip_id = %s", (value, trip_id)
    )


def stop_change(db, trip_id, when, relationship, planned, delay):
    leaves = planned if delay is None else planned + timedelta(seconds=delay)
    db.execute(
        "INSERT INTO rt_stop_time_change (source, trip_id, service_date, stop_key_from_id,"
        " stop_key, fetched_at, snapshot_id, stop_id, arrival_time, arrival_delay,"
        " departure_time, departure_delay, schedule_relationship)"
        " SELECT source, trip_id, service_date, stop_key_from_id, stop_key, %s, 's', stop_id,"
        " %s, %s, %s, %s, %s FROM rt_stop_time_latest WHERE trip_id = %s AND stop_sequence = 2",
        (when, leaves, delay, leaves, delay, relationship, trip_id),
    )
    db.execute(
        "UPDATE rt_stop_time_latest SET schedule_relationship = %s"
        " WHERE trip_id = %s AND stop_sequence = 2",
        (relationship, trip_id),
    )


def about(db, w):
    alert = db.execute(
        "SELECT rule, minutes, p, fetched_at FROM engine.alert WHERE watch_id = %s", (w,)
    ).fetchall()
    scores = db.execute(
        "SELECT minutes FROM engine.score WHERE watch_id = %s ORDER BY 1 DESC", (w,)
    ).fetchall()
    outcome = db.execute(
        "SELECT a_off, b_off, held FROM engine.outcome WHERE watch_id = %s", (w,)
    ).fetchone()
    return alert, [m for (m,) in scores], outcome


def test_alerts_as_soon_as_b_is_cancelled_and_stops_scoring(engine):
    eng, db, _, ids = engine
    relate(db, "B3", at("09:32"), "CANCELED")

    eng.run_once()

    alert, scores, outcome = about(db, ids["B3"])
    assert alert == [("B cancelled", None, None, at("09:32"))]
    assert scores == []
    assert outcome == (None, "cancelled", False)
    assert len(about(db, ids["E2"])[1]) == 3


def test_alerts_when_a_skips_the_stop_unless_the_rider_was_told_already(engine):
    eng, db, _, ids = engine
    stop_change(db, "A1", at("09:56"), "SKIPPED", at("10:00"), None)

    eng.run_once()

    alert, scores, outcome = about(db, ids["E2"])
    assert alert == [("A skipped", None, None, at("09:56"))]
    assert scores == [20, 10]
    assert outcome == ("skipped", None, False)
    for b, rule in (("B1", "two in a row"), ("B3", "sure at 20")):
        alert, scores, outcome = about(db, ids[b])
        assert [a[0] for a in alert] == [rule]
        assert scores == [20, 10]
        assert outcome == ("skipped", None, False)


def test_a_cancellation_that_is_taken_back_stays_the_only_alert(engine):
    eng, db, _, ids = engine
    relate(db, "B3", at("09:32"), "CANCELED")
    relate(db, "B3", at("09:35"), "SCHEDULED")

    eng.run_once()

    alert, scores, outcome = about(db, ids["B3"])
    assert alert == [("B cancelled", None, None, at("09:32"))]
    assert scores == []
    assert outcome == (None, None, True)


def test_waits_with_a_cancellation_until_30_minutes_before_a(engine):
    eng, db, _, ids = engine
    relate(db, "B3", at("09:10"), "CANCELED")
    stop_change(db, "B1", at("09:10"), "SKIPPED", at("10:03"), None)
    stop_change(db, "B1", at("09:20"), "SCHEDULED", at("10:03"), 30)

    eng.run_once()

    assert about(db, ids["B3"])[0] == [("B cancelled", None, None, at("09:30"))]
    alert, scores, _ = about(db, ids["B1"])
    assert [a[0] for a in alert] == ["two in a row"]
    assert scores == [20, 10, 5]


def test_a_cancellation_after_the_departure_is_no_alert(engine):
    eng, db, _, ids = engine
    relate(db, "B3", at("10:12"), "CANCELED")

    eng.run_once()

    alert, scores, outcome = about(db, ids["B3"])
    assert [a[0] for a in alert] == ["sure at 20"]
    assert scores == [20, 10, 5]
    assert outcome == (None, "cancelled", None)


def test_a_late_train_can_still_be_cancelled_after_its_planned_time(engine):
    eng, db, _, ids = engine
    stop_change(db, "B3", at("09:50"), "SCHEDULED", at("10:08"), 300)
    relate(db, "B3", at("10:12"), "CANCELED")

    eng.run_once()

    seen = db.execute(
        "SELECT cancelled_at FROM engine.watch WHERE watch_id = %s", (ids["B3"],)
    ).fetchone()
    assert seen == (at("10:12"),)
    assert about(db, ids["B3"])[2] == (None, "cancelled", False)


@pytest.mark.parametrize(
    "moment, before, moments, alert_at",
    [
        (20, 1, [20, 10, 5], 10),
        (20, 0, [10, 5], 5),
        (10, 1, [10, 5], 5),
        (10, 0, [5], 5),
        (5, 0, [], None),
    ],
)
def test_a_late_rider_gets_only_the_moments_left(engine, moment, before, moments, alert_at):
    eng, db, a1, _ = engine
    b1 = a1.filter(pl.col("b_trip_id") == "B1").row(0, named=True)
    last = b1[f"live_at_{moment}"] - timedelta(minutes=before)
    db.execute("DELETE FROM rt_snapshot WHERE fetched_at > %s", (last,))
    db.execute("DELETE FROM rt_snapshot_written WHERE snapshot_id::timestamptz > %s", (last,))
    eng.run_once()

    w = watch(db, b1)
    eng.scorer = lambda saved, part, h: np.full(part.height, 0.7)
    add_snapshots(db, f"{last + timedelta(minutes=1):%H:%M}", "11:15")
    eng.run_once()

    alert, scores, outcome = about(db, w)
    assert scores == moments
    assert [a[1] for a in alert] == ([alert_at] if alert_at else [])
    assert outcome == (None, None, b1["held"])


def test_leaves_a_connection_alone_until_an_hour_before(engine):
    eng, db, _, ids = engine
    db.execute("DELETE FROM rt_snapshot")
    db.execute("DELETE FROM rt_snapshot_written")
    add_snapshots(db, "08:50", "08:59")
    eng.run_once()
    before = table(db, "SELECT a_trip_id, scored_from FROM engine.watch")
    assert before.null_count().row(0) == (len(ids), len(ids))

    add_snapshots(db, "09:00", "11:15")
    eng.run_once()

    after = table(db, "SELECT a_trip_id, scored_from FROM engine.watch")
    assert after.rows() == [("A1", 20)] * len(ids)
    assert table(db, "SELECT count(*) AS n FROM engine.score")["n"][0] == 3 * len(ids)


def test_notes_when_it_was_done_with_each_snapshot(engine):
    eng, db, _, _ = engine
    n = eng.run_once()

    done = table(db, "SELECT snapshot_id, fetched_at, finished_at FROM engine.processed")
    assert done.height == n
    assert done["fetched_at"].max() == at("11:15")
    assert done.sort("fetched_at")["finished_at"].is_sorted()


def test_running_again_changes_nothing(engine):
    eng, db, _, _ = engine
    eng.run_once()
    before = table(db, "SELECT count(*) AS n FROM engine.score")["n"][0]

    assert eng.run_once() == 0
    assert table(db, "SELECT count(*) AS n FROM engine.score")["n"][0] == before


def snapshots(db, *rows):
    for hhmm, expected, written in rows:
        db.execute(
            "INSERT INTO rt_snapshot (snapshot_id, source, fetched_at, trip_updates, dead_letters)"
            " VALUES (%s, 'production', %s, %s, 0)",
            (hhmm, at(hhmm), expected),
        )
        if written:
            db.execute("INSERT INTO rt_snapshot_written VALUES (%s, %s)", (hhmm, written))


@pytest.mark.parametrize(
    "rows, ready",
    [
        ([("09:00", 5, 5), ("09:01", 5, 3), ("09:02", 5, 0)], ["09:00"]),
        ([("09:00", 5, 4), ("09:01", 5, 5)], ["09:00", "09:01"]),
        ([("09:00", 5, 5), ("09:01", 0, 0)], ["09:00", "09:01"]),
        ([("09:00", 5, 4), ("09:01", 0, 0)], []),
    ],
    ids=["stops at a half-written one", "lost record", "no feed", "no feed after half-written"],
)
def test_takes_only_snapshots_that_are_fully_written(db, tmp_path, rows, ready):
    snapshots(db, *rows)
    eng = Engine(db, {"facts": {"commit": "test"}}, tmp_path)

    assert [s for s, _ in eng.next_snapshots()] == ready


def test_goes_on_once_the_rest_is_written(db, tmp_path):
    snapshots(db, ("09:00", 5, 3))
    eng = Engine(db, {"facts": {"commit": "test"}}, tmp_path)
    assert eng.run_once() == 0

    db.execute("UPDATE rt_snapshot_written SET trip_updates = 5")

    assert eng.run_once() == 1
    assert eng.run_once() == 0
