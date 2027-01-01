from datetime import date, datetime, timedelta

import polars as pl
import pytest
from test_engine_live import dataset
from test_transfers_build import DAY, X, Y, at, seed

from umstieg.engine.draw import draw

KEYS = [
    "a_route_id",
    "a_stop_id",
    "a_arr_plan",
    "b_route_id",
    "b_stop_id",
    "b_dep_plan",
    "b_last_stop_id",
]
LONG_AGO = datetime.fromisoformat("2026-01-01T00:00+00:00")
EVERY_DAY = (
    "INSERT INTO gtfs_calendar VALUES (1, %s, true, true, true, true, true, true, true, %s, %s)"
)


def clock(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return h * 3600 + m * 60


def plan_trip(db, trip_id, route_id, service_id, stops):
    db.execute(
        "INSERT INTO gtfs_trip (feed_id, trip_id, route_id, service_id) VALUES (1, %s, %s, %s)",
        (trip_id, route_id, service_id),
    )
    for seq, (stop_id, seconds) in enumerate(stops, start=1):
        db.execute(
            "INSERT INTO gtfs_stop (feed_id, stop_id) VALUES (1, %s) ON CONFLICT DO NOTHING",
            (stop_id,),
        )
        db.execute(
            "INSERT INTO gtfs_stop_time (feed_id, trip_id, stop_sequence, stop_id, arrival_time,"
            " departure_time) VALUES (1, %s, %s, %s, %s, %s)",
            (trip_id, seq, stop_id, seconds, seconds),
        )


@pytest.fixture
def timetable(db):
    seed(db)
    db.execute("CREATE TABLE gtfs_stop_time_1 PARTITION OF gtfs_stop_time FOR VALUES IN (1)")
    db.execute(EVERY_DAY, ("daily", DAY - timedelta(days=5), DAY + timedelta(days=5)))
    return db


def watched(db, day: date = DAY) -> pl.DataFrame:
    cur = db.execute(
        f"SELECT {', '.join(KEYS)} FROM engine.watch WHERE drawn_for = %s ORDER BY watch_id", (day,)
    )
    return pl.DataFrame(cur.fetchall(), schema=KEYS, orient="row")


def test_draws_the_same_connections_as_the_dataset(timetable):
    db = timetable
    trips = db.execute(
        "SELECT trip_id, route_id FROM rt_trip_latest"
        " WHERE schedule_relationship = 'SCHEDULED' AND route_id <> 'RG' ORDER BY trip_id"
    ).fetchall()
    for trip_id, route_id in trips:
        stops = db.execute(
            "SELECT stop_id, extract(epoch FROM coalesce("
            "   arrival_time - make_interval(secs => arrival_delay),"
            "   departure_time - make_interval(secs => departure_delay))"
            "   - service_date::timestamp AT TIME ZONE 'Europe/Berlin')::int"
            " FROM rt_stop_time_latest WHERE trip_id = %s ORDER BY stop_sequence",
            (trip_id,),
        ).fetchall()
        seconds = 40 if route_id == "RA" else 0
        plan_trip(db, trip_id, route_id, "daily", [(s, t + seconds) for s, t in stops])

    n = draw(db, DAY, LONG_AGO, 1, 1)
    db.commit()

    expected = (
        dataset(db)
        .filter(pl.col("a_route_id") != "RG")
        .rename({"from_stop_id": "a_stop_id", "to_stop_id": "b_stop_id"})
    )
    assert n == expected.height > 3
    assert watched(db).sort(KEYS).rows() == expected.select(KEYS).sort(KEYS).rows()


def test_follows_the_calendar_across_midnight(timetable):
    db = timetable
    plan_trip(db, "late", "RA", "daily", [("first", clock("23:40")), (X, clock("23:58"))])
    plan_trip(db, "night", "RB", "daily", [(Y, clock("24:02")), ("T1", clock("24:20"))])
    plan_trip(db, "early", "RC", "daily", [(Y, clock("00:03")), ("T2", clock("00:20"))])
    plan_trip(db, "extra", "RD", "once", [(Y, clock("00:04")), ("T3", clock("00:20"))])
    db.execute("INSERT INTO gtfs_calendar_date VALUES (1, 'once', %s, 1)", (DAY + timedelta(1),))

    assert draw(db, DAY, LONG_AGO, 1, 1) == 3
    assert watched(db).select("a_arr_plan", "b_route_id", "b_dep_plan").rows() == [
        (at("22:58"), "RB", at("23:02")),
        (at("22:58"), "RC", at("23:03")),
        (at("22:58"), "RD", at("23:04")),
    ]

    db.commit()

    db.execute("INSERT INTO gtfs_calendar_date VALUES (1, 'daily', %s, 2)", (DAY + timedelta(2),))
    assert draw(db, DAY + timedelta(1), LONG_AGO, 1, 1) == 1
    assert watched(db, DAY + timedelta(1))["b_route_id"].to_list() == ["RB"]


def many(db):
    for i in range(60):
        start = clock("08:00") + i * 600
        plan_trip(db, f"a{i}", "RA", "daily", [("first", start), (X, start + 300)])
        plan_trip(db, f"b{i}", "RB", "daily", [(Y, start + 480), ("T1", start + 900)])


def test_the_draw_can_be_repeated_and_changes_from_day_to_day(timetable):
    db = timetable
    many(db)
    assert draw(db, DAY, LONG_AGO, 2, 2) > 0
    first = watched(db)
    assert draw(db, DAY, LONG_AGO, 2, 2) is None
    assert watched(db).equals(first)

    db.commit()

    db.execute("DELETE FROM engine.watch")
    draw(db, DAY, LONG_AGO, 2, 2)
    assert watched(db).equals(first)
    db.commit()

    db.execute("DELETE FROM engine.watch")
    draw(db, DAY, LONG_AGO, 1, 1)
    everything = watched(db)
    assert first.height < everything.height == 60
    assert first.join(everything, on=KEYS, how="anti").is_empty()
    db.commit()

    draw(db, DAY + timedelta(1), LONG_AGO, 2, 2)
    later = watched(db, DAY + timedelta(1)).with_columns(
        pl.col("a_arr_plan", "b_dep_plan") - timedelta(days=1)
    )
    assert not later.equals(first)


def test_leaves_out_arrivals_that_have_passed(timetable):
    db = timetable
    many(db)

    assert draw(db, DAY, at("12:00"), 1, 1) == 30
    assert watched(db)["a_arr_plan"].min() > at("12:00")
