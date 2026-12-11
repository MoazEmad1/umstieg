import argparse
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from umstieg.baselines import HORIZONS, day_type, days_between, table
from umstieg.model import fit, sample_fraction, split_day, with_history
from umstieg.repair import floors, running_max
from umstieg.uncertainty import aggregate, brier_diff, draws, interval

MIDDLE = (3, 4, 5, 6)


def fit_on(data_dir: Path, days: list[date], history_days: int, rows: int, seed: int):
    fraction = sample_fraction(data_dir, days, rows)
    sample = pl.concat(
        [
            split_day(with_history(data_dir, d, history_days), fraction, seed + i)[0]
            for i, d in enumerate(days)
        ],
        how="vertical_relaxed",
    )
    fitted = fit(sample, seed, kinds=("free",))
    floor = floors(sample)
    return fitted, floor, fraction, sample.height


def unsampled(data_dir: Path, days: list[date], history_days: int, fraction: float, seed: int):
    for i, d in enumerate(days):
        yield d, split_day(with_history(data_dir, d, history_days), fraction, seed + i)[1]


def score(fitted: dict, floor: dict[int, float], frame: pl.DataFrame) -> pl.DataFrame:
    held = frame["held"].to_numpy()
    return pl.concat(
        [
            aggregate(held, running_max(fitted, frame, "free", h, floor[h])).with_columns(
                minutes=pl.lit(h, dtype=pl.Int32)
            )
            for h in HORIZONS
        ]
    )


def gap(frame: pl.DataFrame, tenths=None) -> float:
    if tenths is not None:
        frame = frame.filter(pl.col("tenth").is_in(tenths))
    rows = frame["rows"].sum()
    if rows == 0:
        return float("nan")
    return (frame["held"].sum() - frame["sum_p"].sum()) / rows


def per_day(days_table: pl.DataFrame, model: str, rows_set: str, minutes: int = 5) -> list[dict]:
    picked = days_table.filter(
        (pl.col("model") == model) & (pl.col("set") == rows_set) & (pl.col("minutes") == minutes)
    )
    out = []
    for (day,), group in sorted(picked.group_by("day"), key=lambda x: x[0]):
        out.append(
            {
                "day": day,
                "day_type": day_type(day),
                "middle_rows": int(group.filter(pl.col("tenth").is_in(MIDDLE))["rows"].sum()),
                "middle_gap": 100 * gap(group, MIDDLE),
                "day_offset": 100 * gap(group),
            }
        )
    return out


def agreement(rows: list[dict]) -> tuple[int, float]:
    middle = np.array([r["middle_gap"] for r in rows])
    offset = np.array([r["day_offset"] for r in rows])
    same = int(np.sum(np.sign(middle) == np.sign(offset)))
    return same, float(np.corrcoef(middle, offset)[0, 1])


def weekend_mean(rows: list[dict]) -> float:
    picked = [abs(r["middle_gap"]) for r in rows if r["day_type"] != "weekday"]
    return float(np.mean(picked)) if picked else float("nan")


def fmt(rows: list[dict]) -> list[dict]:
    return [{k: f"{v:.2f}" if isinstance(v, float) else v for k, v in r.items()} for r in rows]


def by_day_type(days_table: pl.DataFrame, model: str, minutes: int) -> pl.DataFrame:
    return (
        days_table.filter(
            (pl.col("model") == model) & (pl.col("set") == "test") & (pl.col("minutes") == minutes)
        )
        .with_columns(
            day_type=pl.col("day").map_elements(day_type, return_dtype=pl.String),
        )
        .group_by("day_type", "tenth")
        .agg(pl.col("rows", "sum_p", "held").sum())
        .with_columns(
            predicted=pl.col("sum_p") / pl.col("rows"),
            share_held=pl.col("held") / pl.col("rows"),
        )
        .select(
            "day_type", (pl.col("tenth") / 10).alias("group"), "rows", "predicted", "share_held"
        )
        .sort("day_type", "group")
    )


def report(days_table: pl.DataFrame, count: int, bootstrap_seed: int) -> str:
    parts = []
    test = {m: per_day(days_table, m, "test") for m in ("one_weekend", "two_weekends")}
    for name, rows in test.items():
        same, corr = agreement(rows)
        parts += [
            f"Test days, {name}, 5 minutes, in points",
            table(fmt(rows)),
            f"Same sign on {same} of {len(rows)} days, correlation {corr:.3f}",
            f"Mean absolute middle gap on weekend days: {weekend_mean(rows):.2f}",
            "",
        ]
    one, two = weekend_mean(test["one_weekend"]), weekend_mean(test["two_weekends"])
    parts += [f"Weekend ratio, two weekends over one: {two / one:.3f}", ""]

    train = per_day(days_table, "one_weekend", "unsampled")
    parts += [
        "Unsampled rows of the training days, one_weekend, 5 minutes, in points",
        table(fmt(train)),
        "",
    ]

    test_table = days_table.filter(pl.col("set") == "test").with_columns(seed=pl.lit(0))
    n_days = test_table["day"].n_unique()
    s, d = draws(1, n_days, count, bootstrap_seed)
    week = (np.array([0]), np.arange(n_days)[None, :])
    scores = []
    for h in HORIZONS:
        row = {"minutes": h}
        for m in ("one_weekend", "two_weekends"):
            picked = test_table.filter((pl.col("model") == m) & (pl.col("minutes") == h))
            row[m] = f"{picked['sse'].sum() / picked['rows'].sum():.6f}"
        a, b = ("one_weekend", h), ("two_weekends", h)
        low, high = interval(brier_diff(test_table, a, b, s, d))
        row["one_minus_two"] = f"{brier_diff(test_table, a, b, *week)[0]:.6f}"
        row["low"] = f"{low:.6f}"
        row["high"] = f"{high:.6f}"
        scores.append(row)
    parts += [f"Brier score on the test days; interval from {count} draws of days", table(scores)]

    for m in ("one_weekend", "two_weekends"):
        for h in HORIZONS:
            with pl.Config(tbl_rows=-1, float_precision=4):
                parts += ["", f"Reliability by type of day, {m} at {h} minutes"]
                parts.append(str(by_day_type(days_table, m, h)))
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Compare one and two training weekends.")
    parser.add_argument("one_first", type=date.fromisoformat)
    parser.add_argument("one_last", type=date.fromisoformat)
    parser.add_argument("two_first", type=date.fromisoformat)
    parser.add_argument("two_last", type=date.fromisoformat)
    parser.add_argument("first_test_day", type=date.fromisoformat)
    parser.add_argument("last_test_day", type=date.fromisoformat)
    parser.add_argument("--history-days", type=int, default=7)
    parser.add_argument("--train-rows", type=int, default=4_000_000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--draws", type=int, default=10_000)
    parser.add_argument("--data", type=Path, default=Path("../data/datasets/transfers"))
    parser.add_argument("--days-table", type=Path, required=True)
    args = parser.parse_args(argv)

    plans = {
        "one_weekend": days_between(args.one_first, args.one_last),
        "two_weekends": days_between(args.two_first, args.two_last),
    }
    test_days = days_between(args.first_test_day, args.last_test_day)
    print(f"Test days {test_days[0]} to {test_days[-1]}")

    fits, parts = {}, []
    for name, days in plans.items():
        fitted, floor, fraction, rows = fit_on(
            args.data, days, args.history_days, args.train_rows, args.seed
        )
        fits[name] = (fitted, floor)
        rounds = ", ".join(str(fitted["models"][("free", h)].n_iter_) for h in HORIZONS)
        floors_text = ", ".join(f"{floor[h]:.0f}" for h in HORIZONS)
        print(
            f"{name}: {days[0]} to {days[-1]}, {rows} training rows, "
            f"rounds {rounds}, floors {floors_text} s"
        )
        if name == "one_weekend":
            for d, rest in unsampled(args.data, days, args.history_days, fraction, args.seed):
                parts.append(
                    score(fitted, floor, rest).with_columns(
                        model=pl.lit(name), set=pl.lit("unsampled"), day=pl.lit(d)
                    )
                )

    for d in test_days:
        frame = with_history(args.data, d, args.history_days)
        for name, (fitted, floor) in fits.items():
            parts.append(
                score(fitted, floor, frame).with_columns(
                    model=pl.lit(name), set=pl.lit("test"), day=pl.lit(d)
                )
            )

    days_table = (
        pl.concat(parts)
        .select("model", "set", "day", "minutes", "tenth", "rows", "sum_p", "held", "sse")
        .sort("model", "set", "day", "minutes", "tenth")
    )
    args.days_table.parent.mkdir(parents=True, exist_ok=True)
    days_table.write_csv(args.days_table)
    print()
    print(report(days_table, args.draws, args.seed), end="")


if __name__ == "__main__":
    main()
