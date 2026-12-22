import io

import polars as pl

from umstieg.db import connect

SQL = """
COPY (
  WITH active AS (
    (SELECT service_id FROM gtfs_calendar
      WHERE feed_id = {feed} AND wednesday AND DATE '{day}' BETWEEN start_date AND end_date
     UNION
     SELECT service_id FROM gtfs_calendar_date
      WHERE feed_id = {feed} AND date = '{day}' AND exception_type = 1)
    EXCEPT
    SELECT service_id FROM gtfs_calendar_date
     WHERE feed_id = {feed} AND date = '{day}' AND exception_type = 2
  ),
  stops AS (
    SELECT t.route_id, s.stop_id,
           first_value(s.stop_id) OVER (
             PARTITION BY s.trip_id ORDER BY s.stop_sequence DESC
           ) AS last
    FROM gtfs_trip t JOIN active USING (service_id)
    JOIN gtfs_stop_time s ON s.feed_id = t.feed_id AND s.trip_id = t.trip_id
    WHERE t.feed_id = {feed}
  )
  SELECT route_id, stop_id, last, count(*) FROM stops GROUP BY 1, 2, 3
) TO STDOUT CSV
"""


def planned(feed: int, day: str) -> pl.DataFrame:
    out = io.BytesIO()
    with connect() as conn, conn.cursor() as cur:
        with cur.copy(SQL.format(feed=feed, day=day)) as rows:
            for chunk in rows:
                out.write(chunk)
    out.seek(0)
    names = ["route", "stop", "last_stop", "n"]
    types = dict.fromkeys(names[:3], pl.String)
    return pl.read_csv(out, has_header=False, new_columns=names, schema_overrides=types)


def known(new: pl.DataFrame, old: pl.DataFrame, on: list[str]) -> float:
    return new.join(old.select(on).unique(), on=on, how="semi")["n"].sum() / new["n"].sum()


november = planned(2, "2026-11-25")
before = planned(2, "2026-12-02")
after = planned(3, "2026-12-16")
print("Share of a Wednesday's planned stops whose key was also in an earlier Wednesday's plan")
for on in (["route"], ["route", "stop"], ["route", "stop", "last_stop"]):
    print(
        f"{' + '.join(on):26} 2 Dec in 25 Nov {known(before, november, on):.1%}   "
        f"16 Dec in 2 Dec {known(after, before, on):.1%}"
    )
