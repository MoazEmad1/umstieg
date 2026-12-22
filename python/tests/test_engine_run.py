import numpy as np
import polars as pl
import pytest
from test_engine_live import dataset, watch
from test_transfers_build import add_snapshots, at, seed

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
    add_snapshots(db, "09:00", "10:45")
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

    assert eng.run_once() == 106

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
    assert progress == at("10:45")


def test_a_departure_without_a_delay_leaves_the_outcome_open(engine):
    eng, db, a1, ids = engine
    db.execute("UPDATE rt_stop_time_latest SET departure_delay = NULL WHERE trip_id = 'B1'")
    eng.run_once()

    out = table(db, "SELECT watch_id, a_arr, b_dep, held FROM engine.outcome")
    b1 = out.filter(pl.col("watch_id") == ids["B1"]).row(0, named=True)
    assert b1["a_arr"] is not None
    assert (b1["b_dep"], b1["held"]) == (None, None)
    assert out.filter(pl.col("watch_id") != ids["B1"])["held"].null_count() == 0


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
