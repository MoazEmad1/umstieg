import argparse
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl

from umstieg.db import connect
from umstieg.transfers import sql

PLAN = ["a_route_id", "from_stop_id", "a_arr_plan", "b_route_id", "to_stop_id", "b_dep_plan"]
RAIL = ("S-Bahn", "U-Bahn")
SEED = 24

PLAN_ONLY = """
UPDATE stop_event SET arr_plan = coalesce(arr_plan, arr), dep_plan = coalesce(dep_plan, dep)
WHERE cancelled AND (arr_plan IS NULL OR dep_plan IS NULL);
"""
RUNS_ANYWAY = """
CREATE TEMP TABLE runs_anyway AS
SELECT DISTINCT e.trip_id, e.service_date, e.stop_key_from_id, e.stop_key
FROM stop_event e
JOIN stop_event r
  ON r.stop_id = e.stop_id AND r.route_id = e.route_id AND NOT r.cancelled
 AND (date_trunc('minute', r.arr_plan) = date_trunc('minute', e.arr_plan)
      OR date_trunc('minute', r.dep_plan) = date_trunc('minute', e.dep_plan))
WHERE e.cancelled;
"""
PICK = """
SELECT DISTINCT ON (c.{side}_trip_id, c.{side}_service_date)
       c.a_route_id, c.from_stop_id, c.a_arr_plan, c.b_route_id, c.to_stop_id, c.b_dep_plan,
       c.b_last_stop_id, ra.route_type AS a_type, rb.route_type AS b_type,
       c.{side}_{event} AS off_plan
FROM connection c
CROSS JOIN LATERAL (SELECT r.route_type FROM gtfs_route r WHERE r.route_id = c.a_route_id
                    ORDER BY r.feed_id DESC LIMIT 1) ra
CROSS JOIN LATERAL (SELECT r.route_type FROM gtfs_route r WHERE r.route_id = c.b_route_id
                    ORDER BY r.feed_id DESC LIMIT 1) rb
WHERE {where}
  AND c.a_arr_plan >= %(start)s AND c.a_arr_plan < %(end)s
  AND NOT EXISTS (SELECT 1 FROM runs_anyway x
                  WHERE x.trip_id = c.{side}_trip_id AND x.service_date = c.{side}_service_date
                    AND x.stop_key_from_id = c.{side}_stop_key_from_id
                    AND x.stop_key = c.{side}_stop_key)
ORDER BY c.{side}_trip_id, c.{side}_service_date,
         md5(c.{side}_stop_key || c.a_trip_id || c.b_trip_id)
"""


def cancelled(day: date, start: datetime, end: datetime, n: int) -> pl.DataFrame:
    build, _ = sql().split("CREATE TEMP TABLE build_stats")
    events, rest = build.split("CREATE INDEX ON stop_event (stop_id, dep_plan);")
    arrivals = "WHERE NOT e.cancelled"
    assert rest.count(arrivals) == 1
    picked = []
    with connect() as conn:
        conn.execute("CREATE TEMP TABLE build_day (day date NOT NULL)")
        conn.execute("INSERT INTO build_day VALUES (%s)", (day,))
        conn.execute(events)
        conn.execute(PLAN_ONLY)
        conn.execute("CREATE INDEX ON stop_event (stop_id, dep_plan)")
        conn.execute("ANALYZE stop_event")
        conn.execute(RUNS_ANYWAY)
        conn.execute("SAVEPOINT events")
        for side, event, chosen, where in (
            ("a", "arr_plan", rest.replace(arrivals, "WHERE e.cancelled"), "NOT c.b_cancelled"),
            ("b", "dep_plan", rest, "c.b_cancelled"),
        ):
            conn.execute(chosen)
            cur = conn.execute(
                PICK.format(side=side, event=event, where=where), {"start": start, "end": end}
            )
            rows = pl.DataFrame(
                cur.fetchall(),
                schema=[c.name for c in cur.description],
                orient="row",
                infer_schema_length=None,
            )
            print(f"{side.upper()} cancelled or skipped: {rows.height} trips to pick from")
            rail = {"109": "S-Bahn", "400": "U-Bahn"}
            picked.append(
                rows.sample(min(n // 2, rows.height), seed=SEED)
                .with_columns(
                    pl.col("a_type", "b_type").cast(pl.String).replace(rail),
                    kind=pl.lit("cancelled"),
                    off_side=pl.lit(side),
                    row=pl.lit(None, pl.Int64),
                )
                .rename({"a_type": "a_mode", "b_type": "b_mode"})
            )
            conn.execute("ROLLBACK TO events")
        conn.rollback()
    return pl.concat(picked)


def from_dataset(
    path: Path, start: datetime, end: datetime, n: int, night_until: datetime, night: int
) -> pl.DataFrame:
    columns = [*PLAN, "b_last_stop_id", "a_mode", "b_mode"]
    rows = (
        pl.scan_parquet(path)
        .select(columns)
        .with_row_index("row")
        .with_columns(
            pl.col("row").cast(pl.Int64),
            pl.col("a_arr_plan", "b_dep_plan").dt.convert_time_zone("UTC"),
        )
        .filter(pl.col("a_arr_plan").is_between(start, end, closed="left"))
        .collect()
    )
    chosen = rows.sample(min(n, rows.height), seed=SEED).with_columns(kind=pl.lit("random"))
    early = rows.filter(pl.col("a_arr_plan") < night_until).join(chosen, on="row", how="anti")
    more = early.sample(min(night, early.height), seed=SEED).with_columns(kind=pl.lit("night"))
    return pl.concat([chosen, more]).with_columns(
        off_side=pl.lit(None, pl.String), off_plan=pl.lit(None, pl.Datetime("us", "UTC"))
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--start", type=datetime.fromisoformat, required=True)
    parser.add_argument("--end", type=datetime.fromisoformat, required=True)
    parser.add_argument("--random", type=int, default=3000)
    parser.add_argument("--night", type=int, default=300)
    parser.add_argument("--night-until", type=datetime.fromisoformat, required=True)
    parser.add_argument("--cancelled", type=int, default=300)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    day = date.fromisoformat(args.dataset.stem)
    parts = [
        from_dataset(args.dataset, args.start, args.end, args.random, args.night_until, args.night)
    ]
    if args.cancelled:
        off = cancelled(day, args.start, args.end, args.cancelled)
        parts.append(off.select(parts[0].columns).cast(parts[0].schema))
    riders = pl.concat(parts)
    for column, mode in (("a_arr_plan", "a_mode"), ("b_dep_plan", "b_mode")):
        riders = riders.with_columns(
            pl.when(pl.col(mode).is_in(RAIL))
            .then(pl.col(column).dt.truncate("1m"))
            .otherwise(pl.col(column))
        )
    riders = riders.with_columns(add_at=pl.col("a_arr_plan") - timedelta(hours=1)).sort("add_at")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    riders.write_parquet(args.out)
    print(riders.group_by("kind", "off_side").len().sort("kind", "off_side"))


if __name__ == "__main__":
    main()
