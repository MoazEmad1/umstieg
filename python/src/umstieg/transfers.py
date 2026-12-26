import argparse
import hashlib
import json
import subprocess
from datetime import UTC, date, datetime, timedelta
from importlib import resources
from pathlib import Path

import polars as pl
import psycopg

from umstieg.baselines import days_between
from umstieg.db import connect

HORIZONS = (5, 10, 20)
BERLIN = "Europe/Berlin"


def read_sql(name: str) -> str:
    return resources.files("umstieg").joinpath(f"sql/{name}.sql").read_text()


def sql() -> str:
    return read_sql("connections") + "\n" + read_sql("transfers")


def easter_sunday(year: int) -> date:
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


def berlin_holidays(year: int) -> set[date]:
    easter = easter_sunday(year)
    return {
        date(year, 1, 1),
        date(year, 3, 8),
        easter - timedelta(days=2),
        easter + timedelta(days=1),
        date(year, 5, 1),
        easter + timedelta(days=39),
        easter + timedelta(days=50),
        date(year, 10, 3),
        date(year, 12, 25),
        date(year, 12, 26),
    }


def add_derived(df: pl.DataFrame) -> pl.DataFrame:
    years = df.select(pl.col("a_arr_plan").dt.convert_time_zone(BERLIN).dt.year().unique())
    holidays = sorted(set().union(*(berlin_holidays(y) for y in years.to_series())))
    local_plan = pl.col("a_arr_plan").dt.convert_time_zone(BERLIN)

    def seconds(later: str, earlier: str) -> pl.Expr:
        return (pl.col(later) - pl.col(earlier)).dt.total_seconds()

    out = df.with_columns(
        planned_gap=seconds("b_dep_plan", "a_arr_plan"),
        actual_gap=seconds("b_dep", "a_arr"),
        hour=local_plan.dt.hour(),
        weekday=local_plan.dt.weekday(),
        holiday=local_plan.dt.date().is_in(holidays),
    ).with_columns(
        slack=pl.col("planned_gap") - pl.col("min_transfer_time"),
        held=pl.col("actual_gap") >= pl.col("min_transfer_time"),
    )
    for h in HORIZONS:
        a_fc, b_fc = f"a_fc_{h}", f"b_fc_{h}"
        out = (
            out.with_columns(
                pl.col(a_fc).is_not_null().alias(f"a_from_feed_{h}"),
                pl.col(b_fc).is_not_null().alias(f"b_from_feed_{h}"),
                pl.col(a_fc).fill_null(pl.col("a_arr_plan")),
                pl.col(b_fc).fill_null(pl.col("b_dep_plan")),
            )
            .with_columns(forecast_gap=seconds(b_fc, a_fc))
            .rename({"forecast_gap": f"forecast_gap_{h}"})
        )
        a_live, b_live, at = f"a_fc_live_{h}", f"b_fc_live_{h}", f"live_at_{h}"
        out = (
            out.with_columns(pl.col(a_live, b_live, at).cast(out.schema["a_arr"]))
            .with_columns(
                (pl.col(at).is_not_null() & (pl.col(at) < pl.col("a_arr"))).alias(f"live_ok_{h}"),
                pl.col(a_live).is_not_null().alias(f"a_from_feed_live_{h}"),
                pl.col(b_live).is_not_null().alias(f"b_from_feed_live_{h}"),
                pl.col(a_live).fill_null(pl.col("a_arr_plan")),
                pl.col(b_live).fill_null(pl.col("b_dep_plan")),
            )
            .with_columns(
                seconds(b_live, a_live).alias(f"forecast_gap_live_{h}"),
                seconds("a_arr", at).alias(f"live_lead_{h}"),
            )
        )
    return out


BATCH = 200_000


def read_rows(conn: psycopg.Connection, query: str) -> pl.DataFrame:
    with conn.cursor(name="transfer_rows") as cur:
        batches = pl.read_database(
            query,
            connection=cur,
            iter_batches=True,
            batch_size=BATCH,
            infer_schema_length=None,
        )
        frames = list(batches)
    return pl.concat(frames, how="vertical_relaxed") if frames else pl.DataFrame()


def set_day(cur: psycopg.Cursor, day: date) -> None:
    cur.execute("CREATE TEMP TABLE build_day (day date NOT NULL)")
    cur.execute("INSERT INTO build_day VALUES (%s)", (day,))


def build_day(conn: psycopg.Connection, day: date) -> tuple[pl.DataFrame, dict[str, int]]:
    with conn.cursor() as cur:
        set_day(cur, day)
        cur.execute(sql())
        cur.execute("SELECT * FROM build_stats")
        names = [c.name for c in cur.description]
        stats = dict(zip(names, cur.fetchone(), strict=True))
    df = read_rows(conn, "SELECT * FROM transfer_row")
    if df.is_empty():
        raise RuntimeError(f"no transfers found for {day}; is that day in Postgres?")
    return add_derived(df), stats


def git_commit() -> str:
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True).stdout
    return head + ("-dirty" if dirty.strip() else "")


def manifest(day: date, df: pl.DataFrame, stats: dict[str, int], commit: str) -> dict:
    return {
        "dataset": "transfers",
        "day": day.isoformat(),
        "rows": df.height,
        "held": int(df["held"].sum()),
        "sql_sha256": hashlib.sha256(sql().encode()).hexdigest(),
        "git_commit": commit,
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "stats": {k: int(v) for k, v in stats.items()},
    }


def write(out_dir: Path, day: date, df: pl.DataFrame, meta: dict) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{day.isoformat()}.parquet"
    df.write_parquet(path)
    (out_dir / f"{day.isoformat()}.json").write_text(json.dumps(meta, indent=2) + "\n")
    return path


def day_range(text: str) -> list[date]:
    first, _, last = text.partition("..")
    return days_between(date.fromisoformat(first), date.fromisoformat(last or first))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Build the transfer dataset for some days.")
    parser.add_argument("days", help="comma-separated days or ranges, e.g. 2026-11-25..2026-11-29")
    parser.add_argument("--out", type=Path, default=Path("../data/datasets/transfers"))
    args = parser.parse_args(argv)
    commit = git_commit()
    for day in [d for text in args.days.split(",") for d in day_range(text.strip())]:
        with connect() as conn:
            df, stats = build_day(conn, day)
        meta = manifest(day, df, stats, commit)
        path = write(args.out, day, df, meta)
        print(f"{day}: {meta['rows']} rows, {meta['held']} held, {path}")


if __name__ == "__main__":
    main()
