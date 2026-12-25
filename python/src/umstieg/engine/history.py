import argparse
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import polars as pl

from umstieg.db import connect
from umstieg.engine.counts import COLUMNS, has_counts, write_counts
from umstieg.transfers import build_day, git_commit, manifest, write


def missing(out_dir: Path, until: date, days: int) -> list[date]:
    wanted = [until - timedelta(days=i) for i in range(days, 0, -1)]
    return [d for d in wanted if not has_counts(out_dir, d)]


def commit() -> str:
    return os.environ.get("UMSTIEG_COMMIT") or git_commit()


def build(conn, out_dir: Path, until: date, days: int) -> dict[date, str]:
    result = {}
    for day in missing(out_dir, until, days):
        if (out_dir / f"{day.isoformat()}.json").exists():
            rows = pl.read_parquet(out_dir / f"{day.isoformat()}.parquet", columns=COLUMNS)
            write_counts(out_dir, day, rows)
            result[day] = "counted"
            continue
        try:
            df, stats = build_day(conn, day)
        except RuntimeError as e:
            conn.rollback()
            result[day] = f"skipped: {e}"
            continue
        conn.rollback()
        write(out_dir, day, df, manifest(day, df, stats, commit()))
        write_counts(out_dir, day, df)
        result[day] = f"{df.height} rows"
    return result


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Build the recent days the engine needs.")
    parser.add_argument("--out", type=Path, default=Path("../data/datasets/live"))
    parser.add_argument("--days", type=int, default=8)
    parser.add_argument("--until", type=date.fromisoformat, default=datetime.now(UTC).date())
    args = parser.parse_args(argv)

    with connect() as conn:
        for day, what in build(conn, args.out, args.until, args.days).items():
            print(f"{day}: {what}", flush=True)


if __name__ == "__main__":
    main()
