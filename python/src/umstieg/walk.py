import argparse
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from umstieg.baselines import HORIZONS, days_between, load, predict_day, table
from umstieg.live import LIVE_COLUMNS, all_live, live_view
from umstieg.model import SOURCE_COLUMNS, fit, sample_fraction, split_day
from umstieg.repair import floors, running_max
from umstieg.sharpness import parse_range
from umstieg.uncertainty import aggregate, brier_diff, draws, interval

DRAWN = tuple(range(60, 421, 60))
FIXED_WALKS = (120, 180, 300)
WALKS = ("listed", *FIXED_WALKS)
EXTRA = ("listed_walk",)
MODELS = ("feed", "fixed", "walk", "per_w")


def day_frame(data_dir: Path, day: date, history_days: int) -> pl.DataFrame:
    span = days_between(day - timedelta(days=history_days), day)
    columns = SOURCE_COLUMNS + LIVE_COLUMNS + ["actual_gap"]
    return predict_day(load(data_dir, span, columns), day, history_days)


def walk_expr(walk: str | int) -> pl.Expr:
    if walk == "listed":
        return pl.col("min_transfer_time")
    return pl.lit(walk, dtype=pl.Int64)


def at_walk(frame: pl.DataFrame, walk: pl.Expr) -> pl.DataFrame:
    return (
        frame.with_columns(
            *[pl.col("min_transfer_time").alias(f"listed_walk_{h}") for h in HORIZONS],
            rider_walk=walk,
        )
        .with_columns(
            pl.col("slack") + pl.col("min_transfer_time") - pl.col("rider_walk"),
            held=pl.col("actual_gap") >= pl.col("rider_walk"),
            **{
                f"feed_{h}": (pl.col(f"forecast_gap_{h}") >= pl.col("rider_walk")).cast(pl.Float64)
                for h in HORIZONS
            },
        )
        .with_columns(min_transfer_time=pl.col("rider_walk"))
        .drop("rider_walk")
    )


def drawn(frame: pl.DataFrame, seed: int) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    walks = pl.Series("drawn_walk", rng.choice(DRAWN, size=frame.height), dtype=pl.Int64)
    return at_walk(frame.with_columns(walks), pl.col("drawn_walk")).drop("drawn_walk")


def training_frames(live: pl.DataFrame, seed: int):
    yield "fixed", at_walk(live, walk_expr("listed")), ()
    yield "walk", drawn(live, seed), EXTRA
    for w in FIXED_WALKS:
        yield f"per {w}", at_walk(live, walk_expr(w)), ()


def fit_all(data_dir: Path, days: list[date], history_days: int, rows: int, seed: int):
    fraction = sample_fraction(data_dir, days, rows)
    sample = pl.concat(
        [
            split_day(day_frame(data_dir, d, history_days), fraction, seed + i)[0]
            for i, d in enumerate(days)
        ],
        how="vertical_relaxed",
    )
    live = live_view(all_live(sample))
    del sample
    fits, floor, held = {}, {}, {}
    for name, frame, extra in training_frames(live, seed):
        fits[name] = fit(frame, seed, kinds=("free",), extra=extra)
        floor[name] = floors(frame)
        held[name] = float(frame["held"].mean())
    return fits, floor, held, live.height


def predictions(fits: dict, floor: dict, frame: pl.DataFrame, walk, h: int) -> dict:
    def repaired(name: str) -> np.ndarray:
        return running_max(fits[name], frame, "free", h, floor[name][h])

    out = {
        "feed": frame[f"feed_{h}"].to_numpy(),
        "fixed": repaired("fixed"),
        "walk": repaired("walk"),
    }
    if walk != "listed":
        out["per_w"] = repaired(f"per {walk}")
    return out


def score_day(fits: dict, floor: dict, frame: pl.DataFrame, day: date) -> list[pl.DataFrame]:
    parts = []
    for h in HORIZONS:
        base = live_view(frame.filter(pl.col(f"live_ok_{h}")))
        for walk in WALKS:
            view = at_walk(base, walk_expr(walk))
            held = view["held"].to_numpy()
            short = (view["slack"] < 0).to_numpy()
            for name, p in predictions(fits, floor, view, walk, h).items():
                for subset, keep in (("all", slice(None)), ("short", short)):
                    if subset == "short" and not short.any():
                        continue
                    parts.append(
                        aggregate(held[keep], p[keep]).with_columns(
                            model=pl.lit(name),
                            walk=pl.lit(str(walk)),
                            subset=pl.lit(subset),
                            day=pl.lit(day),
                            minutes=pl.lit(h, dtype=pl.Int32),
                        )
                    )
    return parts


def keyed(days_table: pl.DataFrame, subset: str = "all") -> pl.DataFrame:
    return days_table.filter(pl.col("subset") == subset).with_columns(
        model=pl.col("model") + " at " + pl.col("walk"), seed=pl.lit(0)
    )


def brier_of(days_table: pl.DataFrame, model: str, walk: str, h: int, subset="all") -> float:
    picked = days_table.filter(
        (pl.col("model") == model)
        & (pl.col("walk") == walk)
        & (pl.col("minutes") == h)
        & (pl.col("subset") == subset)
    )
    rows = picked["rows"].sum()
    return picked["sse"].sum() / rows if rows else float("nan")


def comparisons() -> list[tuple[str, str, str, str]]:
    out = [("feed minus walk model", "feed", "walk", str(w)) for w in WALKS]
    out += [("fixed minus walk model", "fixed", "walk", str(w)) for w in WALKS]
    out += [("walk model minus per-w", "walk", "per_w", str(w)) for w in FIXED_WALKS]
    return out


def reliability_rows(days_table: pl.DataFrame, model: str, walk: str, h: int) -> pl.DataFrame:
    return (
        days_table.filter(
            (pl.col("model") == model)
            & (pl.col("walk") == walk)
            & (pl.col("minutes") == h)
            & (pl.col("subset") == "all")
        )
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


def report(days_table: pl.DataFrame, count: int, seed: int) -> str:
    parts = []
    walks = [str(w) for w in WALKS]

    feed_rows = days_table.filter((pl.col("model") == "feed") & (pl.col("minutes") == 5))
    shares = []
    for walk in walks:
        picked = feed_rows.filter(pl.col("walk") == walk)
        total = picked.filter(pl.col("subset") == "all")["rows"].sum()
        short = picked.filter(pl.col("subset") == "short")["rows"].sum()
        held = picked.filter(pl.col("subset") == "all")["held"].sum()
        shares.append(
            {
                "rider_walk": walk,
                "rows": total,
                "held": f"{held / total:.4f}",
                "planned_gap_below_walk": f"{short / total:.4f}",
            }
        )
    parts += ["Rows at 5 minutes, share held and share with a planned gap below the walk"]
    parts.append(table(shares))

    for subset, title in (("all", "all rows"), ("short", "rows with a planned gap below the walk")):
        briers = [
            {
                "minutes": h,
                "rider_walk": walk,
                **{
                    m: f"{brier_of(days_table, m, walk, h, subset):.6f}"
                    for m in MODELS
                    if not (m == "per_w" and walk == "listed")
                },
            }
            for h in HORIZONS
            for walk in walks
            if not (subset == "short" and walk == "listed")
        ]
        parts += ["", f"Brier score, {title}", table(briers)]

    test_table = keyed(days_table)
    n_days = test_table["day"].n_unique()
    s, d = draws(1, n_days, count, seed)
    whole = (np.array([0]), np.arange(n_days)[None, :])
    diffs = []
    for name, a, b, walk in comparisons():
        for h in HORIZONS:
            first, second = (f"{a} at {walk}", h), (f"{b} at {walk}", h)
            low, high = interval(brier_diff(test_table, first, second, s, d))
            days_lower = sum(
                int(brier_diff(test_table, first, second, np.array([0]), np.array([[i]]))[0] < 0)
                for i in range(n_days)
            )
            diffs.append(
                {
                    "comparison": name,
                    "rider_walk": walk,
                    "minutes": h,
                    "difference": f"{brier_diff(test_table, first, second, *whole)[0]:.6f}",
                    "low": f"{low:.6f}",
                    "high": f"{high:.6f}",
                    "days_first_lower": days_lower,
                }
            )
    with pl.Config(tbl_rows=-1, fmt_str_lengths=60):
        parts += ["", f"Brier differences; interval from {count} draws of days", table(diffs)]

    gaps = []
    for m in ("walk", "fixed", "per_w"):
        for walk in walks:
            if m == "per_w" and walk == "listed":
                continue
            row = {"model": m, "rider_walk": walk}
            for h in HORIZONS:
                rel = reliability_rows(days_table, m, walk, h)
                worst = rel.row(int(rel["gap"].abs().arg_max()), named=True)
                row[f"largest_gap_{h}"] = f"{worst['gap']:.2f}"
                row[f"group_{h}"] = worst["group"]
            gaps.append(row)
    with pl.Config(tbl_rows=-1):
        parts += ["", "Largest reliability gap in points (share held minus predicted)"]
        parts.append(table(gaps))

    for m in ("walk", "fixed"):
        for walk in walks:
            rel = reliability_rows(days_table, m, walk, 5)
            with pl.Config(tbl_rows=-1, float_precision=4):
                parts += ["", f"Reliability over all test days, {m} at walk {walk}, 5 minutes"]
                parts.append(str(rel))
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Make the walk time the rider's own input.")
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
    fits, floor, held, rows = fit_all(
        args.data, train_days, args.history_days, args.train_rows, args.seed
    )
    print(f"Training days {train_days[0]} to {train_days[-1]}, {rows} live rows")
    for name, fitted in fits.items():
        rounds = ", ".join(str(fitted["models"][("free", h)].n_iter_) for h in HORIZONS)
        print(
            f"{name}: held {held[name]:.4f}, rounds {rounds}, floors "
            + ", ".join(f"{floor[name][h]:.0f}" for h in HORIZONS)
            + " s"
        )
    print("Test days " + ", ".join(d.isoformat() for d in test_days))
    print()

    parts = []
    for d in test_days:
        parts += score_day(fits, floor, day_frame(args.data, d, args.history_days), d)
    days_table = (
        pl.concat(parts)
        .select(
            "model", "walk", "subset", "day", "minutes", "tenth", "rows", "sum_p", "held", "sse"
        )
        .sort("model", "walk", "subset", "day", "minutes", "tenth")
    )
    args.days_table.parent.mkdir(parents=True, exist_ok=True)
    days_table.write_csv(args.days_table)
    print(report(days_table, args.draws, args.seed), end="")


if __name__ == "__main__":
    main()
