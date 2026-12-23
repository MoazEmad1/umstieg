from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from umstieg.baselines import (
    CONNECTION,
    HORIZONS,
    day_type,
    days_between,
    history_tables,
    load,
    with_history,
)
from umstieg.model import SOURCE_COLUMNS
from umstieg.repair import running_max
from umstieg.transfers import BERLIN
from umstieg.walk import at_walk

SQL = (Path(__file__).with_name("inputs.sql")).read_text()
LINK = (Path(__file__).with_name("link.sql")).read_text()
TEXT = ("a_route_id", "a_mode", "from_stop_id", "b_route_id", "b_mode", "to_stop_id")
SCHEMA = {
    "watch_id": pl.Int64,
    "walk_seconds": pl.Int64,
    **{c: pl.String for c in TEXT},
    "b_last_stop_id": pl.String,
    "min_transfer_time": pl.Int64,
    "walk_from_timetable": pl.Boolean,
    "a_arr_plan": pl.Datetime("us", "UTC"),
    "b_dep_plan": pl.Datetime("us", "UTC"),
    "a_fc": pl.Datetime("us", "UTC"),
    "b_fc": pl.Datetime("us", "UTC"),
    "a_off": pl.String,
    "b_off": pl.String,
    "a_last": pl.Datetime("us", "UTC"),
    "b_last": pl.Datetime("us", "UTC"),
    "cancelled_at": pl.Datetime("us", "UTC"),
}


CANCEL_FROM = timedelta(minutes=30)


def link(conn, watch_ids: list[int]) -> None:
    for side, plan, event in (("a", "arr_plan", "arrival"), ("b", "dep_plan", "departure")):
        conn.execute(LINK.format(side=side, plan=plan, event=event), {"watch_ids": watch_ids})


def read_inputs(conn, watch_ids: list[int], fetched_at: datetime) -> pl.DataFrame:
    with conn.cursor() as cur:
        cur.execute(SQL, {"watch_ids": watch_ids, "fetched_at": fetched_at})
        names = [c.name for c in cur.description]
        rows = cur.fetchall()
    return pl.DataFrame(rows, schema=names, orient="row", infer_schema_length=None).cast(SCHEMA)


def a_value() -> pl.Expr:
    return pl.col("a_fc").fill_null(pl.col("a_arr_plan"))


def due(inputs: pl.DataFrame, fetched_at: datetime, scored: set) -> list[tuple[int, int]]:
    out = []
    for watch_id, value in inputs.select("watch_id", a_value()).iter_rows():
        for h in HORIZONS:
            if (watch_id, h) not in scored and value - timedelta(minutes=h) <= fetched_at:
                out.append((watch_id, h))
    return out


def cancelled(inputs: pl.DataFrame, fetched_at: datetime) -> dict[int, str]:
    out = {}
    for r in inputs.with_columns(a=a_value()).iter_rows(named=True):
        if r["cancelled_at"] or r["a"] - CANCEL_FROM > fetched_at:
            continue
        for side in ("a", "b"):
            if r[f"{side}_off"] and r[f"{side}_last"] > fetched_at:
                out[r["watch_id"]] = f"{side.upper()} {r[f'{side}_off']}"
                break
    return out


def frame(inputs: pl.DataFrame) -> pl.DataFrame:
    def seconds(later: pl.Expr, earlier: pl.Expr) -> pl.Expr:
        return (later - earlier).dt.total_seconds()

    a_fc = a_value()
    b_fc = pl.col("b_fc").fill_null(pl.col("b_dep_plan"))
    return (
        inputs.filter(pl.col("min_transfer_time").is_not_null())
        .with_columns(
            day=a_fc.dt.date(),
            hour=pl.col("a_arr_plan").dt.convert_time_zone(BERLIN).dt.hour(),
            slack=seconds(pl.col("b_dep_plan"), pl.col("a_arr_plan")) - pl.col("min_transfer_time"),
            actual_gap=pl.lit(None, dtype=pl.Int64),
            held=pl.lit(None, dtype=pl.Boolean),
            **{f"forecast_gap_{h}": seconds(b_fc, a_fc) for h in HORIZONS},
            **{f"a_from_feed_{h}": pl.col("a_fc").is_not_null() for h in HORIZONS},
            **{f"b_from_feed_{h}": pl.col("b_fc").is_not_null() for h in HORIZONS},
        )
        .with_columns(
            day_type=pl.col("day").map_elements(day_type, return_dtype=pl.String),
        )
    )


def present_days(data_dir: Path, day: date, history_days: int) -> list[date]:
    days = days_between(day - timedelta(days=history_days), day - timedelta(days=1))
    return [d for d in days if (data_dir / f"{d.isoformat()}.parquet").exists()]


def history_for(data_dir: Path, day: date, history_days: int) -> dict:
    present = present_days(data_dir, day, history_days)
    if present:
        rows = load(data_dir, present, SOURCE_COLUMNS)
    else:
        rows = pl.DataFrame(
            schema={
                **{c: pl.String for c in CONNECTION},
                "a_mode": pl.String,
                "b_mode": pl.String,
                "slack": pl.Int64,
                "held": pl.Boolean,
                "day": pl.Date,
                "day_type": pl.String,
            }
        )
    return history_tables(rows, day)


def view(rows: pl.DataFrame, tables: dict) -> pl.DataFrame:
    walk = pl.col("walk_seconds").fill_null(pl.col("min_transfer_time"))
    return at_walk(with_history(rows, tables), walk)


def score(saved: dict, rows: pl.DataFrame, h: int) -> np.ndarray:
    return running_max(saved["fitted"], rows, "free", h, saved["floor"][h])
