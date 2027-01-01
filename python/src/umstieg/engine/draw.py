import argparse
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from umstieg.db import connect
from umstieg.transfers import BERLIN

SQL = (Path(__file__).with_name("draw.sql")).read_text()
ARRIVALS = 60
CONNECTIONS = 60
WATCH = (
    "INSERT INTO engine.watch (drawn_for, a_route_id, a_stop_id, a_arr_plan,"
    " b_route_id, b_stop_id, b_dep_plan, b_last_stop_id)"
    " SELECT %s, a_route_id, a_stop_id, a_arr_plan, b_route_id, b_stop_id, b_dep_plan,"
    "        b_last_stop_id"
    " FROM drawn WHERE a_arr_plan > %s"
    " ORDER BY a_arr_plan, a_trip_id, a_stop_sequence, b_route_id, b_last_stop_id"
)


def draw(
    conn, day: date, after: datetime, arrivals: int = ARRIVALS, connections: int = CONNECTIONS
) -> int | None:
    drawn = "SELECT EXISTS (SELECT 1 FROM engine.watch WHERE drawn_for = %s)"
    if conn.execute(drawn, (day,)).fetchone()[0]:
        return None
    conn.execute("SET LOCAL work_mem = '64MB'")
    conn.execute(
        "CREATE TEMP TABLE draw_day ON COMMIT DROP AS"
        " SELECT %s::date AS day, max(feed_id) AS feed_id, %s::int AS arrivals,"
        " %s::int AS connections FROM gtfs_feed",
        (day, arrivals, connections),
    )
    conn.execute(SQL)
    return conn.execute(WATCH, (day, after)).rowcount


def main(argv: list[str] | None = None) -> None:
    today = datetime.now(ZoneInfo(BERLIN)).date()
    parser = argparse.ArgumentParser(description="Draw random connections for the engine to watch.")
    parser.add_argument(
        "days", nargs="*", type=date.fromisoformat, default=[today, today + timedelta(days=1)]
    )
    args = parser.parse_args(argv)

    counts = {}
    with connect() as conn:
        for day in args.days:
            n = counts[day] = draw(conn, day, datetime.now(UTC))
            conn.commit()
            print(f"{day}: {'already drawn' if n is None else f'{n} connections'}", flush=True)
    if empty := [str(day) for day, n in counts.items() if n == 0]:
        raise SystemExit(f"no connections drawn for {', '.join(empty)}")


if __name__ == "__main__":
    main()
