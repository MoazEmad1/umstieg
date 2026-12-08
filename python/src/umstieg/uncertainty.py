import argparse
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from umstieg.baselines import HORIZONS, days_between, table
from umstieg.model import fit, predict, training_sample, with_history
from umstieg.repair import floors, running_max

MODELS = ("model", "free", "constrained", "feed", "history")


def comparisons() -> list[tuple[str, tuple[str, int], tuple[str, int]]]:
    out = [(f"feed minus model at {h}", ("feed", h), ("model", h)) for h in HORIZONS]
    out += [(f"feed at 5 minus model at {h}", ("feed", 5), ("model", h)) for h in (10, 20)]
    out += [(f"constrained minus model at {h}", ("constrained", h), ("model", h)) for h in HORIZONS]
    out += [(f"model minus free at {h}", ("model", h), ("free", h)) for h in HORIZONS]
    out.append(("history minus feed at 5", ("history", 5), ("feed", 5)))
    return out


def aggregate(held: np.ndarray, p: np.ndarray) -> pl.DataFrame:
    return (
        pl.DataFrame({"held": held, "p": p})
        .with_columns(
            tenth=(pl.col("p") * 10).floor().clip(0, 9).cast(pl.Int8),
            sq=(pl.col("p") - pl.col("held").cast(pl.Float64)) ** 2,
        )
        .group_by("tenth")
        .agg(
            rows=pl.len(),
            sum_p=pl.col("p").sum(),
            held=pl.col("held").cast(pl.Int64).sum(),
            sse=pl.col("sq").sum(),
        )
        .sort("tenth")
    )


def score_day(fitted: dict, frame: pl.DataFrame, floor: dict[int, float]) -> pl.DataFrame:
    held = frame["held"].to_numpy()
    parts = []
    for h in HORIZONS:
        free = predict(fitted, frame, "free", h)
        scores = {
            "model": running_max(fitted, frame, "free", h, floor[h]),
            "free": free,
            "constrained": predict(fitted, frame, "boosting", h),
            "feed": frame[f"feed_{h}"].to_numpy(),
            "history": frame["history"].to_numpy(),
        }
        for name in MODELS:
            parts.append(
                aggregate(held, scores[name]).with_columns(
                    model=pl.lit(name), minutes=pl.lit(h, dtype=pl.Int32)
                )
            )
    return pl.concat(parts)


def grid(days_table: pl.DataFrame, model: str, minutes: int, column: str, tenth=None):
    seeds = sorted(days_table["seed"].unique())
    days = sorted(days_table["day"].unique())
    picked = days_table.filter((pl.col("model") == model) & (pl.col("minutes") == minutes))
    if tenth is not None:
        picked = picked.filter(pl.col("tenth") == tenth)
    sums = picked.group_by("seed", "day").agg(pl.col(column).sum())
    out = np.zeros((len(seeds), len(days)))
    for seed, day, value in sums.iter_rows():
        out[seeds.index(seed), days.index(day)] = value
    return out


def draws(n_seeds: int, n_days: int, count: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    return rng.integers(n_seeds, size=count), rng.integers(n_days, size=(count, n_days))


def pooled(values: np.ndarray, s: np.ndarray, d: np.ndarray) -> np.ndarray:
    return values[s[:, None], d].sum(axis=1)


def brier_diff(days_table, a, b, s, d) -> np.ndarray:
    rows = grid(days_table, *a, "rows")
    diff = grid(days_table, *a, "sse") - grid(days_table, *b, "sse")
    return pooled(diff, s, d) / pooled(rows, s, d)


def gap(days_table, a, s, d, tenth=4) -> np.ndarray:
    rows = grid(days_table, *a, "rows", tenth)
    excess = grid(days_table, *a, "held", tenth) - grid(days_table, *a, "sum_p", tenth)
    return pooled(excess, s, d) / pooled(rows, s, d)


def interval(values: np.ndarray) -> tuple[float, float]:
    low, high = np.percentile(values, [2.5, 97.5])
    return float(low), float(high)


def whole_week(seed: int, n_days: int) -> tuple[np.ndarray, np.ndarray]:
    return np.array([seed]), np.arange(n_days)[None, :]


def one_day(seed: int, day: int) -> tuple[np.ndarray, np.ndarray]:
    return np.array([seed]), np.array([[day]])


def report(days_table: pl.DataFrame, count: int, bootstrap_seed: int) -> str:
    seeds = sorted(days_table["seed"].unique())
    days = sorted(days_table["day"].unique())
    s, d = draws(len(seeds), len(days), count, bootstrap_seed)
    week = whole_week(0, len(days))
    parts = []

    spread = []
    for name in MODELS:
        for h in HORIZONS:
            rows = grid(days_table, name, h, "rows")
            sse = grid(days_table, name, h, "sse")
            scores = sse.sum(axis=1) / rows.sum(axis=1)
            spread.append(
                {
                    "model": name,
                    "minutes": h,
                    **{f"seed_{seed}": f"{v:.6f}" for seed, v in zip(seeds, scores, strict=True)},
                    "spread": f"{scores.max() - scores.min():.6f}",
                }
            )
    parts += ["Whole-week Brier score per seed", table(spread)]

    rows = []
    per_day = []
    for label, a, b in comparisons():
        boot = brier_diff(days_table, a, b, s, d)
        low, high = interval(boot)
        daily = [brier_diff(days_table, a, b, *one_day(0, i))[0] for i in range(len(days))]
        rows.append(
            {
                "comparison": label,
                "seed_0": f"{brier_diff(days_table, a, b, *week)[0]:.6f}",
                "low": f"{low:.6f}",
                "high": f"{high:.6f}",
                "days_above_zero": sum(v > 0 for v in daily),
            }
        )
        per_day.append(
            {
                "comparison": label,
                **{str(day): f"{v:.6f}" for day, v in zip(days, daily, strict=True)},
            }
        )
    parts += [
        "",
        f"Brier differences, first minus second; {count} draws of a seed and {len(days)} days",
        table(rows),
        "",
        "Brier differences per day, seed 0",
        table(per_day),
    ]

    gaps = []
    for h in HORIZONS:
        for name in ("model", "free", "constrained"):
            low, high = interval(gap(days_table, (name, h), s, d))
            gaps.append(
                {
                    "model": name,
                    "minutes": h,
                    "seed_0": f"{100 * gap(days_table, (name, h), *week)[0]:.2f}",
                    "low": f"{100 * low:.2f}",
                    "high": f"{100 * high:.2f}",
                }
            )
        diff = gap(days_table, ("constrained", h), s, d) - gap(days_table, ("model", h), s, d)
        low, high = interval(diff)
        point = gap(days_table, ("constrained", h), *week) - gap(days_table, ("model", h), *week)
        gaps.append(
            {
                "model": "constrained minus model",
                "minutes": h,
                "seed_0": f"{100 * point[0]:.2f}",
                "low": f"{100 * low:.2f}",
                "high": f"{100 * high:.2f}",
            }
        )
    daily_gaps = [
        {
            "model": name,
            **{
                str(day): f"{100 * gap(days_table, (name, 5), *one_day(0, i))[0]:.2f}"
                for i, day in enumerate(days)
            },
        }
        for name in ("model", "constrained")
    ]
    parts += [
        "",
        "Gap in the 0.4 group, share held minus mean prediction, in points",
        table(gaps),
        "",
        "Gap in the 0.4 group at 5 minutes per day, seed 0",
        table(daily_gaps),
    ]
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Put intervals on the model comparisons.")
    parser.add_argument("first_train_day", type=date.fromisoformat)
    parser.add_argument("last_train_day", type=date.fromisoformat)
    parser.add_argument("first_test_day", type=date.fromisoformat)
    parser.add_argument("last_test_day", type=date.fromisoformat)
    parser.add_argument("--history-days", type=int, default=7)
    parser.add_argument("--train-rows", type=int, default=4_000_000)
    parser.add_argument("--seeds", type=int, default=5)
    parser.add_argument("--draws", type=int, default=10_000)
    parser.add_argument("--bootstrap-seed", type=int, default=0)
    parser.add_argument("--data", type=Path, default=Path("../data/datasets/transfers"))
    parser.add_argument("--days-table", type=Path, required=True)
    args = parser.parse_args(argv)

    train_days = days_between(args.first_train_day, args.last_train_day)
    test_days = days_between(args.first_test_day, args.last_test_day)
    print(f"Training days {train_days[0]} to {train_days[-1]}")
    print(f"Test days {test_days[0]} to {test_days[-1]}")

    fits = {}
    for seed in range(args.seeds):
        sample = training_sample(args.data, train_days, args.history_days, args.train_rows, seed)
        fitted = fit(sample, seed, kinds=("boosting", "free"))
        floor = floors(sample)
        del sample
        fits[seed] = (fitted, floor)
        rounds = ", ".join(
            f"{kind} {fitted['models'][(kind, h)].n_iter_}"
            for h in HORIZONS
            for kind in ("free", "boosting")
        )
        floors_text = ", ".join(f"{floor[h]:.0f}" for h in HORIZONS)
        print(f"Seed {seed}: rounds at 5, 10, 20 minutes: {rounds}; floors {floors_text} s")

    parts = []
    test_rows = 0
    for day in test_days:
        frame = with_history(args.data, day, args.history_days)
        test_rows += frame.height
        for seed, (fitted, floor) in fits.items():
            parts.append(
                score_day(fitted, frame, floor).with_columns(
                    seed=pl.lit(seed, dtype=pl.Int32), day=pl.lit(day)
                )
            )
    days_table = pl.concat(parts).select(
        "seed", "day", "model", "minutes", "tenth", "rows", "sum_p", "held", "sse"
    )
    args.days_table.parent.mkdir(parents=True, exist_ok=True)
    days_table.sort("seed", "day", "model", "minutes", "tenth").write_csv(args.days_table)

    print(f"Test rows: {test_rows}")
    print()
    print(report(days_table, args.draws, args.bootstrap_seed), end="")


if __name__ == "__main__":
    main()
