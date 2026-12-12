import argparse
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from umstieg.baselines import HORIZONS, day_type, days_between, load, predict_day, table
from umstieg.model import SOURCE_COLUMNS, fit, sample_fraction, split_day
from umstieg.repair import floors, running_max
from umstieg.sharpness import calibration_fit, middle, parse_range
from umstieg.uncertainty import aggregate, brier_diff, draws, interval
from umstieg.weekend import by_day_type

NEAREST = 10 * 60
FARTHEST = 70 * 60
MISS_SECONDS = 60
RECENT = ("recent_all", "recent_all_n", "recent_mode", "recent_mode_n")
EVENT_COLUMNS = ["a_arr", "b_dep", "actual_gap", "forecast_gap_5", "a_mode"]


def seconds(column: str) -> pl.Expr:
    return pl.col(column).dt.epoch("s")


def events(data_dir: Path, day: date) -> pl.DataFrame:
    days = [d for d in (day - timedelta(days=1), day) if (data_dir / f"{d}.parquet").exists()]
    frame = pl.concat(
        [pl.read_parquet(data_dir / f"{d}.parquet", columns=EVENT_COLUMNS) for d in days]
    )
    return frame.select(
        over=pl.max_horizontal(seconds("a_arr"), seconds("b_dep")),
        miss=(pl.col("actual_gap") - pl.col("forecast_gap_5")).abs() >= MISS_SECONDS,
        a_mode="a_mode",
    ).sort("over")


def window(over: np.ndarray, miss: np.ndarray, t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    counts = np.concatenate([[0], np.cumsum(miss)])
    high = np.searchsorted(over, t - NEAREST, side="right")
    low = np.searchsorted(over, t - FARTHEST, side="left")
    n = high - low
    with np.errstate(invalid="ignore", divide="ignore"):
        share = np.where(n > 0, (counts[high] - counts[low]) / np.maximum(n, 1), np.nan)
    return share, n


def recent(frame: pl.DataFrame, past: pl.DataFrame) -> pl.DataFrame:
    arrival = frame.select(seconds("a_arr")).to_series().to_numpy()
    modes = frame["a_mode"].fill_null("").to_numpy()
    over = past["over"].to_numpy()
    miss = past["miss"].to_numpy().astype(np.int64)
    past_modes = past["a_mode"].fill_null("").to_numpy()
    columns = {}
    for h in HORIZONS:
        t = arrival - h * 60
        share, n = window(over, miss, t)
        mode_share = np.full(len(t), np.nan)
        mode_n = np.zeros(len(t), dtype=np.int64)
        for mode in np.unique(modes):
            rows = modes == mode
            same = past_modes == mode
            mode_share[rows], mode_n[rows] = window(over[same], miss[same], t[rows])
        columns[f"recent_all_{h}"] = share
        columns[f"recent_all_n_{h}"] = n
        columns[f"recent_mode_{h}"] = mode_share
        columns[f"recent_mode_n_{h}"] = mode_n
    return frame.with_columns(**{k: pl.Series(v) for k, v in columns.items()})


def day_frame(data_dir: Path, day: date, history_days: int) -> pl.DataFrame:
    span = days_between(day - timedelta(days=history_days), day)
    rows = load(data_dir, span, SOURCE_COLUMNS + ["a_arr", "b_dep", "actual_gap"])
    return recent(predict_day(rows, day, history_days), events(data_dir, day))


def fit_both(data_dir: Path, days: list[date], history_days: int, rows: int, seed: int):
    fraction = sample_fraction(data_dir, days, rows)
    sample = pl.concat(
        [
            split_day(day_frame(data_dir, d, history_days), fraction, seed + i)[0]
            for i, d in enumerate(days)
        ],
        how="vertical_relaxed",
    )
    floor = floors(sample)
    fits = {
        "without": fit(sample, seed, kinds=("free",)),
        "with": fit(sample, seed, kinds=("free",), extra=RECENT),
    }
    return fits, floor, sample.height


def day_slope(p: np.ndarray, held: np.ndarray) -> float:
    inside = middle(p)
    return calibration_fit(p[inside], held[inside])[1]


def reliability_rows(days_table: pl.DataFrame, model: str, minutes: int) -> pl.DataFrame:
    return (
        days_table.filter((pl.col("model") == model) & (pl.col("minutes") == minutes))
        .group_by("tenth")
        .agg(pl.col("rows", "sum_p", "held").sum())
        .with_columns(
            predicted=pl.col("sum_p") / pl.col("rows"),
            share_held=pl.col("held") / pl.col("rows"),
        )
        .with_columns(gap=100 * (pl.col("share_held") - pl.col("predicted")))
        .select((pl.col("tenth") / 10).alias("group"), "rows", "predicted", "share_held", "gap")
        .sort("group")
    )


def report(days_table: pl.DataFrame, slopes: pl.DataFrame, count: int, seed: int) -> str:
    parts = []
    test_table = days_table.with_columns(seed=pl.lit(0))
    n_days = test_table["day"].n_unique()
    s, d = draws(1, n_days, count, seed)
    whole = (np.array([0]), np.arange(n_days)[None, :])
    scores = []
    for h in HORIZONS:
        row = {"minutes": h}
        for m in ("without", "with"):
            picked = test_table.filter((pl.col("model") == m) & (pl.col("minutes") == h))
            row[m] = f"{picked['sse'].sum() / picked['rows'].sum():.6f}"
        a, b = ("without", h), ("with", h)
        low, high = interval(brier_diff(test_table, a, b, s, d))
        row["without_minus_with"] = f"{brier_diff(test_table, a, b, *whole)[0]:.6f}"
        row["low"] = f"{low:.6f}"
        row["high"] = f"{high:.6f}"
        days_better = 0
        for i in range(n_days):
            one = (np.array([0]), np.array([[i]]))
            days_better += int(brier_diff(test_table, a, b, *one)[0] > 0)
        row["days_better"] = days_better
        scores.append(row)
    parts += [f"Brier score on the test days; interval from {count} draws of days", table(scores)]

    for h in HORIZONS:
        picked = slopes.filter(pl.col("minutes") == h).sort("day")
        shown = picked.select(
            "day",
            "day_type",
            pl.col("miss_share").round(4),
            pl.col("slope_without").round(4),
            pl.col("slope_with").round(4),
        )
        miss = picked["miss_share"].to_numpy()
        parts += ["", f"Calibration slope per day at {h} minutes", table(shown.to_dicts())]
        for m in ("without", "with"):
            values = picked[f"slope_{m}"].to_numpy()
            spread = float(np.std(values, ddof=1))
            trend = float(np.polyfit(miss, values, 1)[0])
            parts.append(f"{m}: spread {spread:.4f}, regression on miss share {trend:.4f}")

    for h in HORIZONS:
        for m in ("without", "with"):
            rel = reliability_rows(days_table, m, h)
            with pl.Config(tbl_rows=-1, float_precision=4):
                parts += ["", f"Reliability over all test days, {m} at {h} minutes", str(rel)]
            parts.append(f"Largest absolute gap: {rel['gap'].abs().max():.2f} points")

    marked = days_table.with_columns(set=pl.lit("test"))
    for m in ("without", "with"):
        with pl.Config(tbl_rows=-1, float_precision=4):
            parts += ["", f"Reliability by type of day, {m} at 5 minutes"]
            parts.append(str(by_day_type(marked, m, 5)))
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Add the share of recent forecast misses.")
    parser.add_argument("train_first", type=date.fromisoformat)
    parser.add_argument("train_last", type=date.fromisoformat)
    parser.add_argument("test", nargs="+", help="day ranges, e.g. 2026-11-14..2026-11-17")
    parser.add_argument("--history-days", type=int, default=7)
    parser.add_argument("--train-rows", type=int, default=4_000_000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--draws", type=int, default=10_000)
    parser.add_argument("--data", type=Path, default=Path("../data/datasets/transfers"))
    parser.add_argument("--days-table", type=Path, required=True)
    args = parser.parse_args(argv)

    train_days = days_between(args.train_first, args.train_last)
    test_days = [d for text in args.test for d in parse_range(text)]
    fits, floor, rows = fit_both(
        args.data, train_days, args.history_days, args.train_rows, args.seed
    )
    print(f"Training days {train_days[0]} to {train_days[-1]}, {rows} rows")
    for name, fitted in fits.items():
        rounds = ", ".join(str(fitted["models"][("free", h)].n_iter_) for h in HORIZONS)
        print(f"{name}: rounds {rounds}")
    print("Floors " + ", ".join(f"{floor[h]:.0f}" for h in HORIZONS) + " s")
    print("Test days " + ", ".join(d.isoformat() for d in test_days))
    print()

    parts, slopes = [], []
    for d in test_days:
        frame = day_frame(args.data, d, args.history_days)
        held = frame["held"].to_numpy()
        for h in HORIZONS:
            miss = (frame["actual_gap"] - frame[f"forecast_gap_{h}"]).abs() >= MISS_SECONDS
            slope_row = {
                "day": d,
                "day_type": day_type(d),
                "minutes": h,
                "miss_share": float(miss.mean()),
            }
            for name, fitted in fits.items():
                p = running_max(fitted, frame, "free", h, floor[h])
                parts.append(
                    aggregate(held, p).with_columns(
                        model=pl.lit(name), day=pl.lit(d), minutes=pl.lit(h, dtype=pl.Int32)
                    )
                )
                slope_row[f"slope_{name}"] = day_slope(p, held)
            slopes.append(slope_row)

    days_table = (
        pl.concat(parts)
        .select("model", "day", "minutes", "tenth", "rows", "sum_p", "held", "sse")
        .sort("model", "day", "minutes", "tenth")
    )
    args.days_table.parent.mkdir(parents=True, exist_ok=True)
    days_table.write_csv(args.days_table)
    print(report(days_table, pl.DataFrame(slopes), args.draws, args.seed), end="")


if __name__ == "__main__":
    main()
