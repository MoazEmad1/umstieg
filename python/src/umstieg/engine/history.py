import argparse
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from umstieg.db import connect
from umstieg.engine.counts import count_day, has_counts


def missing(out_dir: Path, until: date, days: int) -> list[date]:
    wanted = [until - timedelta(days=i) for i in range(days, 0, -1)]
    return [d for d in wanted if not has_counts(out_dir, d)]


def build(conn, out_dir: Path, until: date, days: int) -> dict[date, int]:
    result = {}
    for day in missing(out_dir, until, days):
        result[day] = count_day(conn, out_dir, day)
        conn.rollback()
    return result


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Count the recent days the engine needs.")
    parser.add_argument("--out", type=Path, default=Path("../data/datasets/live"))
    parser.add_argument("--days", type=int, default=8)
    parser.add_argument("--until", type=date.fromisoformat, default=datetime.now(UTC).date())
    args = parser.parse_args(argv)

    with connect() as conn:
        for day, rows in build(conn, args.out, args.until, args.days).items():
            print(f"{day}: {f'{rows} connections' if rows else 'no data'}", flush=True)


if __name__ == "__main__":
    main()
