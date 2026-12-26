from datetime import date, timedelta
from importlib import resources
from pathlib import Path

import polars as pl
import psycopg

from umstieg.baselines import CONNECTION, day_type, days_between
from umstieg.transfers import read_sql, set_day

SLACK = ["a_mode", "b_mode", "slack_min"]
KEYS = {"connection": CONNECTION, "slack": SLACK}
COLUMNS = [*CONNECTION, "a_mode", "b_mode", "slack", "held"]


def schema(name: str) -> dict:
    types = {k: pl.Int64 if k == "slack_min" else pl.String for k in KEYS[name]}
    return types | {"n": pl.Int64, "held": pl.Int64}


def path(data_dir: Path, day: date, name: str) -> Path:
    return data_dir / "counts" / f"{day.isoformat()}.{name}.parquet"


def has_counts(data_dir: Path, day: date) -> bool:
    return all(path(data_dir, day, name).exists() for name in KEYS)


def save(data_dir: Path, day: date, name: str, counted: pl.DataFrame) -> None:
    out = path(data_dir, day, name)
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_suffix(".part")
    counted.sort(KEYS[name]).write_parquet(partial)
    partial.replace(out)


def write_counts(data_dir: Path, day: date, rows: pl.DataFrame) -> None:
    rows = rows.with_columns(slack_min=pl.col("slack") // 60)
    for name, keys in KEYS.items():
        counted = rows.group_by(keys).agg(
            pl.len().cast(pl.Int64).alias("n"), pl.col("held").sum().cast(pl.Int64)
        )
        save(data_dir, day, name, counted)


def count_day(conn: psycopg.Connection, data_dir: Path, day: date) -> int:
    with conn.cursor() as cur:
        set_day(cur, day)
        cur.execute(read_sql("connections"))
        cur.execute(resources.files("umstieg.engine").joinpath("counts.sql").read_text())
        total = cur.execute("SELECT coalesce(sum(n), 0)::bigint FROM counted").fetchone()[0]
        if not total:
            return 0
        for name, keys in KEYS.items():
            columns = ", ".join(keys)
            cur.execute(
                f"SELECT {columns}, sum(n)::bigint, sum(held)::bigint"
                f" FROM counted GROUP BY {columns}"
            )
            frame = pl.DataFrame(cur.fetchall(), schema=schema(name), orient="row")
            save(data_dir, day, name, frame)
    return total


def present_days(data_dir: Path, day: date, history_days: int) -> list[date]:
    days = days_between(day - timedelta(days=history_days), day - timedelta(days=1))
    return [d for d in days if has_counts(data_dir, d)]


def read(data_dir: Path, days: list[date], name: str) -> pl.DataFrame:
    if not days:
        return pl.DataFrame(schema=schema(name))
    return pl.concat([pl.read_parquet(path(data_dir, d, name)) for d in days])


def share(frame: pl.DataFrame, keys: list[str], name: str) -> pl.DataFrame:
    return (
        frame.group_by(keys)
        .agg(pl.col("held", "n").sum())
        .select(
            *keys,
            (pl.col("held") / pl.col("n")).alias(f"{name}_p"),
            pl.col("n").alias(f"{name}_n"),
        )
    )


def history_for(data_dir: Path, day: date, history_days: int) -> dict:
    present = present_days(data_dir, day, history_days)
    same_kind = [d for d in present if day_type(d) == day_type(day)]
    kind = share(read(data_dir, same_kind, "connection"), CONNECTION, "kind")
    totals = read(data_dir, same_kind, "slack").select(pl.col("held", "n").sum())
    held, n = totals.row(0)
    return {
        "kind": kind,
        "any": share(read(data_dir, present, "connection"), CONNECTION, "any"),
        "slack": share(read(data_dir, present, "slack"), SLACK, "slack"),
        "base_rate": held / n if n else None,
    }
