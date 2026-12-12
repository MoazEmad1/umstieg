import argparse
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from umstieg.baselines import HORIZONS, days_between, load, predict_day, table
from umstieg.model import SOURCE_COLUMNS, fit, sample_fraction, split_day
from umstieg.repair import floors, running_max
from umstieg.sharpness import parse_range
from umstieg.uncertainty import aggregate, brier_diff, draws, interval
from umstieg.weekend import by_day_type

SWAPPED = ("forecast_gap", "a_from_feed", "b_from_feed")
LIVE_COLUMNS = [f"{c}_live_{h}" for h in HORIZONS for c in SWAPPED] + [
    f"{c}_{h}" for h in HORIZONS for c in ("live_ok", "live_lead")
]
MODELS = ("feed_old", "feed_live", "model_old", "model_live", "model_old_on_live")
COMPARISONS = (
    ("feed: live minus old", "feed_live", "feed_old"),
    ("model: live minus old", "model_live", "model_old"),
    ("live: feed minus model", "feed_live", "model_live"),
    ("live rows: old model minus live model", "model_old_on_live", "model_live"),
)
QUANTILES = (0.01, 0.1, 0.25, 0.5, 0.75, 0.9, 0.99)
CLIP = 3600


def day_frame(data_dir: Path, day: date, history_days: int) -> pl.DataFrame:
    span = days_between(day - timedelta(days=history_days), day)
    return predict_day(load(data_dir, span, SOURCE_COLUMNS + LIVE_COLUMNS), day, history_days)


def live_view(frame: pl.DataFrame) -> pl.DataFrame:
    swapped = [pl.col(f"{c}_live_{h}").alias(f"{c}_{h}") for h in HORIZONS for c in SWAPPED]
    feed = [
        (pl.col(f"forecast_gap_live_{h}") >= pl.col("min_transfer_time"))
        .cast(pl.Float64)
        .alias(f"feed_{h}")
        for h in HORIZONS
    ]
    return frame.with_columns(*swapped, *feed)


def all_live(frame: pl.DataFrame) -> pl.DataFrame:
    return frame.filter(pl.all_horizontal(pl.col(f"live_ok_{h}") for h in HORIZONS))


def fit_both(data_dir: Path, days: list[date], history_days: int, rows: int, seed: int):
    fraction = sample_fraction(data_dir, days, rows)
    sample = pl.concat(
        [
            split_day(day_frame(data_dir, d, history_days), fraction, seed + i)[0]
            for i, d in enumerate(days)
        ],
        how="vertical_relaxed",
    )
    live_sample = live_view(all_live(sample))
    fits = {
        "old": fit(sample, seed, kinds=("free",)),
        "live": fit(live_sample, seed, kinds=("free",)),
    }
    return fits, {"old": floors(sample), "live": floors(live_sample)}, sample, live_sample


def scores(fits: dict, floor: dict, frame: pl.DataFrame, h: int) -> dict[str, np.ndarray]:
    old = frame.filter(pl.col(f"live_ok_{h}"))
    live = live_view(old)
    return {
        "feed_old": old[f"feed_{h}"].to_numpy(),
        "feed_live": live[f"feed_{h}"].to_numpy(),
        "model_old": running_max(fits["old"], old, "free", h, floor["old"][h]),
        "model_live": running_max(fits["live"], live, "free", h, floor["live"][h]),
        "model_old_on_live": running_max(fits["old"], live, "free", h, floor["old"][h]),
    }


def moments(frame: pl.DataFrame, h: int) -> dict:
    ok = frame.filter(pl.col(f"live_ok_{h}"))
    shift = h * 60 - ok[f"live_lead_{h}"]
    return {
        "rows": frame.height,
        "left_out": frame.height - ok.height,
        "later": int((shift > 0).sum()),
        "earlier": int((shift < 0).sum()),
        "a_feed_old": int(ok[f"a_from_feed_{h}"].sum()),
        "a_feed_live": int(ok[f"a_from_feed_live_{h}"].sum()),
        "b_feed_old": int(ok[f"b_from_feed_{h}"].sum()),
        "b_feed_live": int(ok[f"b_from_feed_live_{h}"].sum()),
    }


def shift_counts(frame: pl.DataFrame, h: int) -> pl.DataFrame:
    return (
        frame.filter(pl.col(f"live_ok_{h}"))
        .select((h * 60 - pl.col(f"live_lead_{h}")).clip(-CLIP, CLIP).alias("shift"))
        .group_by("shift")
        .len()
        .with_columns(minutes=pl.lit(h, dtype=pl.Int32))
    )


def quantiles(counts: pl.DataFrame) -> list[float]:
    ordered = counts.group_by("shift").agg(pl.col("len").sum()).sort("shift")
    values = ordered["shift"].to_numpy()
    cumulative = np.cumsum(ordered["len"].to_numpy())
    return [float(values[np.searchsorted(cumulative, q * cumulative[-1])]) for q in QUANTILES]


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


def brier_of(days_table: pl.DataFrame, model: str, h: int) -> float:
    picked = days_table.filter((pl.col("model") == model) & (pl.col("minutes") == h))
    return picked["sse"].sum() / picked["rows"].sum()


def report(
    days_table: pl.DataFrame,
    moment_rows: list[dict],
    counts: pl.DataFrame,
    count: int,
    seed: int,
) -> str:
    parts = []
    shown = []
    for h in HORIZONS:
        m = pl.DataFrame([r for r in moment_rows if r["minutes"] == h]).drop("day", "minutes").sum()
        m = m.row(0, named=True)
        kept = m["rows"] - m["left_out"]
        shown.append(
            {
                "minutes": h,
                "rows": m["rows"],
                "left_out": m["left_out"],
                "left_out_share": f"{m['left_out'] / m['rows']:.5f}",
                "later": f"{m['later'] / kept:.4f}",
                "earlier": f"{m['earlier'] / kept:.4f}",
                "same": f"{(kept - m['later'] - m['earlier']) / kept:.4f}",
                "a_feed_old": f"{m['a_feed_old'] / kept:.4f}",
                "a_feed_live": f"{m['a_feed_live'] / kept:.4f}",
                "b_feed_old": f"{m['b_feed_old'] / kept:.4f}",
                "b_feed_live": f"{m['b_feed_live'] / kept:.4f}",
            }
        )
    parts += ["Live moment against the old one, rows kept at each horizon", table(shown)]
    spread = [
        {
            "minutes": h,
            **{f"q{round(q * 100)}": v for q, v in zip(QUANTILES, quantiles(c), strict=True)},
        }
        for h in HORIZONS
        for c in [counts.filter(pl.col("minutes") == h)]
    ]
    parts += ["", f"Live moment minus old moment in seconds, clipped at {CLIP}", table(spread)]

    test_table = days_table.filter(pl.col("model") != "model_old_all").with_columns(seed=pl.lit(0))
    n_days = test_table["day"].n_unique()
    s, d = draws(1, n_days, count, seed)
    whole = (np.array([0]), np.arange(n_days)[None, :])
    briers = [
        {"minutes": h, **{m: f"{brier_of(days_table, m, h):.6f}" for m in MODELS}} for h in HORIZONS
    ]
    parts += ["", "Brier score on rows with a live moment before the arrival", table(briers)]
    parts.append(
        "Old model on all rows: "
        + ", ".join(f"{brier_of(days_table, 'model_old_all', h):.6f}" for h in HORIZONS)
    )

    diffs = []
    for name, a, b in COMPARISONS:
        for h in HORIZONS:
            low, high = interval(brier_diff(test_table, (a, h), (b, h), s, d))
            days_better = sum(
                int(brier_diff(test_table, (a, h), (b, h), np.array([0]), np.array([[i]]))[0] < 0)
                for i in range(n_days)
            )
            diffs.append(
                {
                    "comparison": name,
                    "minutes": h,
                    "difference": f"{brier_diff(test_table, (a, h), (b, h), *whole)[0]:.6f}",
                    "low": f"{low:.6f}",
                    "high": f"{high:.6f}",
                    "days_first_lower": days_better,
                }
            )
    with pl.Config(fmt_str_lengths=60):
        parts += ["", f"Brier differences; interval from {count} draws of days", table(diffs)]

    for m in ("model_live", "model_old_on_live"):
        for h in HORIZONS:
            rel = reliability_rows(days_table, m, h)
            with pl.Config(tbl_rows=-1, float_precision=4):
                parts += ["", f"Reliability over all test days, {m} at {h} minutes", str(rel)]
            parts.append(f"Largest absolute gap: {rel['gap'].abs().max():.2f} points")

    marked = days_table.with_columns(set=pl.lit("test"))
    with pl.Config(tbl_rows=-1, float_precision=4):
        parts += ["", "Reliability by type of day, model_live at 5 minutes"]
        parts.append(str(by_day_type(marked, "model_live", 5)))
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Compare the live prediction moment with the old one."
    )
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
    fits, floor, sample, live_sample = fit_both(
        args.data, train_days, args.history_days, args.train_rows, args.seed
    )
    print(f"Training days {train_days[0]} to {train_days[-1]}")
    print(f"old: {sample.height} rows, live: {live_sample.height} rows")
    for name, fitted in fits.items():
        rounds = ", ".join(str(fitted["models"][("free", h)].n_iter_) for h in HORIZONS)
        print(f"{name}: rounds {rounds}")
        print(f"{name}: floors " + ", ".join(f"{floor[name][h]:.0f}" for h in HORIZONS) + " s")
    print("Test days " + ", ".join(d.isoformat() for d in test_days))
    print()

    parts, moment_rows, counts = [], [], []
    for d in test_days:
        frame = day_frame(args.data, d, args.history_days)
        for h in HORIZONS:
            moment_rows.append({"day": d, "minutes": h, **moments(frame, h)})
            counts.append(shift_counts(frame, h))
            held = frame.filter(pl.col(f"live_ok_{h}"))["held"].to_numpy()
            scored = scores(fits, floor, frame, h)
            scored_all = running_max(fits["old"], frame, "free", h, floor["old"][h])
            for name, p in [*scored.items(), ("model_old_all", scored_all)]:
                y = frame["held"].to_numpy() if name == "model_old_all" else held
                parts.append(
                    aggregate(y, p).with_columns(
                        model=pl.lit(name), day=pl.lit(d), minutes=pl.lit(h, dtype=pl.Int32)
                    )
                )

    days_table = (
        pl.concat(parts)
        .select("model", "day", "minutes", "tenth", "rows", "sum_p", "held", "sse")
        .sort("model", "day", "minutes", "tenth")
    )
    args.days_table.parent.mkdir(parents=True, exist_ok=True)
    days_table.write_csv(args.days_table)
    print(report(days_table, moment_rows, pl.concat(counts), args.draws, args.seed), end="")


if __name__ == "__main__":
    main()
