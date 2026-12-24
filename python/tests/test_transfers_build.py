from datetime import UTC, date, datetime, timedelta

import polars as pl
import pytest

from umstieg import transfers
from umstieg.transfers import build_day, read_rows

DAY = date(2026, 11, 25)
X = "de:11000:900000001::1"
Y = "de:11000:900000001::2"
Z = "de:11000:900000002::1"


def at(hhmm: str, seconds: int = 0) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(2026, 11, 25, h, m, tzinfo=UTC) + timedelta(seconds=seconds)


def add_trip(conn, trip_id, route_id, stops, cancelled=False):
    conn.execute(
        "INSERT INTO rt_trip_latest (source, trip_id, service_date, service_date_inferred,"
        " route_id, schedule_relationship, fetched_at, snapshot_id)"
        " VALUES ('production', %s, %s, false, %s, %s, %s, 's')",
        (trip_id, DAY, route_id, "CANCELED" if cancelled else "SCHEDULED", at("12:00")),
    )
    for seq, (stop_id, arr_plan, arr_delay, dep_plan, dep_delay) in enumerate(stops, start=1):
        conn.execute(
            "INSERT INTO rt_stop_time_latest (source, trip_id, service_date, stop_key_from_id,"
            " stop_key, service_date_inferred, stop_sequence, stop_id, arrival_delay, arrival_time,"
            " departure_delay, departure_time, fetched_at, snapshot_id)"
            " VALUES ('production', %s, %s, true, %s, false, %s, %s, %s, %s, %s, %s, %s, 's')",
            (
                trip_id,
                DAY,
                stop_id,
                seq,
                stop_id,
                arr_delay,
                arr_plan and arr_plan + timedelta(seconds=arr_delay or 0),
                dep_delay,
                dep_plan and dep_plan + timedelta(seconds=dep_delay or 0),
                at("12:00"),
            ),
        )


def add_change(conn, trip_id, stop_id, fetched_at, arrival=None, departure=None):
    conn.execute(
        "INSERT INTO rt_stop_time_change (source, trip_id, service_date, stop_key_from_id,"
        " stop_key, fetched_at, snapshot_id, stop_id, arrival_time, departure_time)"
        " VALUES ('production', %s, %s, true, %s, %s, 's', %s, %s, %s)",
        (trip_id, DAY, stop_id, fetched_at, stop_id, arrival, departure),
    )


def seed(conn):
    for day in (DAY - timedelta(days=1), DAY, DAY + timedelta(days=1)):
        conn.execute("SELECT rt_ensure_partitions(%s)", (day,))
    feed = conn.execute(
        "INSERT INTO gtfs_feed (sha256, archive_path, size_bytes) VALUES ('x', 'x.zip', 1)"
        " RETURNING feed_id"
    ).fetchone()[0]
    for route_id, route_type, name in [
        ("RA", 400, "U9"),
        ("RB", 700, "100"),
        ("RC", 700, "200"),
        ("RD", 900, "M1"),
    ]:
        conn.execute(
            "INSERT INTO gtfs_route (feed_id, route_id, route_short_name, route_type)"
            " VALUES (%s, %s, %s, %s)",
            (feed, route_id, name, route_type),
        )
    conn.execute(
        "INSERT INTO gtfs_stop (feed_id, stop_id, parent_station)"
        " VALUES (%s, %s, %s), (%s, %s, NULL)",
        (feed, X, "de:11000:900000001", feed, Y),
    )
    conn.execute(
        "INSERT INTO gtfs_transfer (feed_id, from_stop_id, to_stop_id, transfer_type,"
        " min_transfer_time) VALUES (%s, %s, %s, 2, 120)",
        (feed, X, Y),
    )

    add_trip(
        conn,
        "A1",
        "RA",
        [
            ("first", None, None, at("09:50"), 0),
            (X, at("10:00"), 120, at("10:00"), 120),
            ("endA", at("10:05"), 120, None, None),
        ],
    )
    add_trip(
        conn,
        "B1",
        "RB",
        [
            ("b0", None, None, at("09:58"), 0),
            (Y, at("10:03"), 30, at("10:03"), 30),
            ("T1", at("10:20"), 0, None, None),
        ],
    )
    add_trip(
        conn,
        "B2",
        "RB",
        [
            ("b0", None, None, at("10:01"), 0),
            (Y, at("10:06"), 0, at("10:06"), 0),
            ("T1", at("10:23"), 0, None, None),
        ],
    )
    add_trip(
        conn,
        "B3",
        "RB",
        [
            ("b0", None, None, at("10:03"), 0),
            (Y, at("10:08"), 0, at("10:08"), 0),
            ("T2", at("10:25"), 0, None, None),
        ],
    )
    add_trip(
        conn,
        "C1",
        "RC",
        [
            ("c0", None, None, at("09:59"), 0),
            (Z, at("10:04"), 0, at("10:04"), 0),
            ("T3", at("10:30"), 0, None, None),
        ],
    )
    add_trip(
        conn,
        "D1",
        "RA",
        [
            ("d0", None, None, at("09:59"), 0),
            (Y, at("10:04"), 0, at("10:04"), 0),
            ("T4", at("10:30"), 0, None, None),
        ],
    )
    add_trip(
        conn,
        "E1",
        "RD",
        [
            ("e0", None, None, at("09:57"), 0),
            (X, at("10:02"), 0, at("10:02"), 0),
            ("T5", at("10:30"), 0, None, None),
        ],
    )
    add_trip(
        conn,
        "E2",
        "RD",
        [
            ("e0", None, None, at("10:00"), 0),
            (X, at("10:05"), 0, at("10:05"), 0),
            ("T5", at("10:33"), 0, None, None),
        ],
    )
    add_trip(
        conn,
        "F1",
        "RC",
        [
            ("f0", None, None, at("09:59"), 0),
            (Y, at("10:04"), 0, at("10:04"), 0),
            ("T6", at("10:30"), 0, None, None),
        ],
        cancelled=True,
    )
    add_trip(
        conn,
        "G1",
        "RG",
        [
            ("g0", None, None, at("09:50"), 0),
            (Y, at("10:04"), 0, at("10:04"), 0),
        ],
    )

    add_change(conn, "A1", X, at("09:40"), arrival=at("10:00"))
    add_change(conn, "A1", X, at("09:55"), arrival=at("10:02"))
    add_change(conn, "B1", Y, at("09:58"), departure=at("10:03", 30))


def test_builds_one_row_per_first_connection_after_the_walk(db):
    seed(db)

    df, stats = build_day(db, DAY)
    rows = {r["b_trip_id"]: r for r in df.filter(pl.col("a_trip_id") == "A1").iter_rows(named=True)}

    assert set(rows) == {"B1", "B3", "E2"}
    assert stats["connections_cancelled"] == 2
    assert stats["departure_only_not_first"] == 0

    b1 = rows["B1"]
    assert b1["a_trip_id"] == "A1"
    assert b1["a_mode"] == "U-Bahn"
    assert b1["b_mode"] == "Bus"
    assert b1["b_last_stop_id"] == "T1"
    assert b1["min_transfer_time"] == 120
    assert b1["walk_from_timetable"] is True
    assert b1["planned_gap"] == 180
    assert b1["slack"] == 60
    assert b1["actual_gap"] == 90
    assert b1["held"] is False

    assert rows["B3"]["b_last_stop_id"] == "T2"
    assert rows["B3"]["held"] is True

    e2 = rows["E2"]
    assert e2["min_transfer_time"] == 180
    assert e2["walk_from_timetable"] is False
    assert e2["b_mode"] == "Tram"


def test_forecasts_use_newest_change_before_each_horizon(db):
    seed(db)

    df, _ = build_day(db, DAY)
    b1 = df.filter((pl.col("a_trip_id") == "A1") & (pl.col("b_trip_id") == "B1")).row(0, named=True)

    assert b1["a_fc_5"] == at("10:02")
    assert b1["a_from_feed_5"] is True
    assert b1["a_fc_10"] == at("10:00")
    assert b1["a_fc_20"] == at("10:00")
    assert b1["b_fc_5"] == at("10:03")
    assert b1["b_from_feed_5"] is False
    assert b1["forecast_gap_5"] == 60
    assert b1["forecast_gap_10"] == 180


def test_ties_on_the_last_stop_time_break_by_stop_sequence(db):
    seed(db)
    add_trip(
        db,
        "H1",
        "RC",
        [
            ("h0", None, None, at("09:59"), 0),
            (Y, at("10:04"), 0, at("10:04"), 0),
            ("Tlast", at("10:30"), 0, None, None),
            ("Tlate", at("10:30"), 0, None, None),
        ],
    )
    db.execute("UPDATE rt_stop_time_latest SET stop_sequence = 9 WHERE stop_key = 'Tlast'")

    df, _ = build_day(db, DAY)
    h1 = df.filter((pl.col("a_trip_id") == "A1") & (pl.col("b_trip_id") == "H1"))

    assert h1["b_last_stop_id"].to_list() == ["Tlast"]


def test_building_twice_gives_the_same_rows(db):
    seed(db)
    db.commit()

    first, _ = build_day(db, DAY)
    db.rollback()
    second, _ = build_day(db, DAY)

    key = ["a_trip_id", "from_stop_id", "b_trip_id", "to_stop_id"]
    assert first.sort(key).equals(second.sort(key))


def add_snapshots(conn, first: str, last: str, skip: tuple[str, ...] = ()):
    t, end = at(first), at(last)
    while t <= end:
        if t.strftime("%H:%M") not in skip:
            conn.execute(
                "INSERT INTO rt_snapshot (snapshot_id, source, fetched_at, trip_updates,"
                " dead_letters) VALUES (%s, 'production', %s, 1, 0)",
                (t.isoformat(), t),
            )
            conn.execute("INSERT INTO rt_snapshot_written VALUES (%s, 1)", (t.isoformat(),))
        t += timedelta(minutes=1)


def a1_b1(df):
    return df.filter((pl.col("a_trip_id") == "A1") & (pl.col("b_trip_id") == "B1")).row(
        0, named=True
    )


def test_live_moment_is_the_first_snapshot_with_a_due_within_the_horizon(db):
    seed(db)
    add_snapshots(db, "09:00", "10:30")

    row = a1_b1(build_day(db, DAY)[0])

    assert row["live_at_5"] == at("09:57")
    assert row["a_fc_live_5"] == at("10:02")
    assert row["live_lead_5"] == 300
    assert row["live_ok_5"] is True
    assert row["live_at_10"] == at("09:50")
    assert row["a_fc_live_10"] == at("10:00")
    assert row["live_lead_10"] == 720
    assert row["live_at_20"] == at("09:40")
    assert row["a_from_feed_live_20"] is True


def test_b_forecast_is_taken_at_the_live_moment(db):
    seed(db)
    add_snapshots(db, "09:00", "10:30")

    row = a1_b1(build_day(db, DAY)[0])

    assert row["b_fc_live_5"] == at("10:03")
    assert row["b_from_feed_live_5"] is False
    assert row["forecast_gap_live_5"] == 60
    assert row["forecast_gap_live_10"] == 180


def test_live_moment_uses_the_planned_arrival_before_any_realtime_value(db):
    seed(db)
    db.execute("DELETE FROM rt_stop_time_change WHERE trip_id = 'A1'")
    add_snapshots(db, "09:00", "10:30")

    row = a1_b1(build_day(db, DAY)[0])

    assert row["live_at_5"] == at("09:55")
    assert row["a_from_feed_live_5"] is False
    assert row["a_fc_live_5"] == at("10:00")
    assert row["live_lead_5"] == 420


def test_the_first_qualifying_snapshot_counts_even_if_the_forecast_moves_away(db):
    seed(db)
    add_change(db, "A1", X, at("09:54"), arrival=at("09:58"))
    add_snapshots(db, "09:00", "10:30")

    row = a1_b1(build_day(db, DAY)[0])

    assert row["live_at_5"] == at("09:54")
    assert row["a_fc_live_5"] == at("09:58")


def test_live_moment_is_always_a_snapshot_time(db):
    seed(db)
    add_snapshots(db, "09:00", "10:30", skip=("09:57", "09:58"))

    row = a1_b1(build_day(db, DAY)[0])

    assert row["live_at_5"] == at("09:59")
    assert row["b_fc_live_5"] == at("10:03", 30)
    assert row["b_from_feed_live_5"] is True
    assert row["live_ok_5"] is True


def test_rows_whose_live_moment_is_not_before_the_arrival_are_marked(db):
    seed(db)
    gap = tuple(
        f"{h:02d}:{m:02d}" for h, m in [(9, 56 + i) for i in range(4)] + [(10, i) for i in range(5)]
    )
    add_snapshots(db, "09:00", "10:30", skip=gap)

    row = a1_b1(build_day(db, DAY)[0])

    assert row["live_at_5"] == at("10:05")
    assert row["live_ok_5"] is False
    assert row["live_ok_10"] is True


@pytest.mark.parametrize("batch", [1000, 100])
def test_reads_a_column_that_starts_empty(db, monkeypatch, batch):
    monkeypatch.setattr(transfers, "BATCH", batch)

    df = read_rows(
        db,
        "SELECT n, CASE WHEN n > 150 THEN timestamptz '2026-11-25 12:00Z' END AS arr"
        " FROM generate_series(1, 300) n ORDER BY n",
    )

    assert df["n"].to_list() == list(range(1, 301))
    assert df["arr"].to_list() == [None] * 150 + [at("12:00")] * 150
