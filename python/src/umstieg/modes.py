import argparse
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from umstieg.baselines import HORIZONS, days_between, table
from umstieg.live import all_live, live_view
from umstieg.model import fit, sample_fraction, split_day
from umstieg.repair import floors, running_max
from umstieg.sharpness import parse_range
from umstieg.uncertainty import aggregate, brier_diff, draws, interval
from umstieg.walk import EXTRA, FIXED_WALKS, at_walk, day_frame, drawn, walk_expr

RAIL_MODES = ("S-Bahn", "U-Bahn")
RAIL_MODELS = ("feed", "walk", "rail", "small_rail")
MIN_PAIR_ROWS = 10_000
MIN_GROUP_ROWS = {"rail": 10_000, "pair": 1_000}


def is_rail() -> pl.Expr:
    return (pl.col("a_mode").is_in(RAIL_MODES) & pl.col("b_mode").is_in(RAIL_MODES)).fill_null(
        False
    )


def pair_label() -> pl.Expr:
    return pl.concat_str(
        pl.col("a_mode").fill_null("none"), pl.lit(" to "), pl.col("b_mode").fill_null("none")
    )


def training_frames(data_dir: Path, days: list[date], history_days: int, rows: int, seed: int):
    fraction = sample_fraction(data_dir, days, rows)
    samples, rails, counts = [], [], []
    for i, d in enumerate(days):
        frame = day_frame(data_dir, d, history_days)
        samples.append(split_day(frame, fraction, seed + i)[0])
        live = all_live(frame)
        rails.append(live.filter(is_rail()))
        counts.append(live.group_by(pair=pair_label()).agg(rows=pl.len()))
        del frame, live
    walk = drawn(live_view(all_live(pl.concat(samples, how="vertical_relaxed"))), seed)
    rail = drawn(live_view(pl.concat(rails, how="vertical_relaxed")), seed)
    small = walk.filter(is_rail())
    pairs = pl.concat(counts).group_by("pair").agg(pl.col("rows").sum())
    return {"walk": walk, "rail": rail, "small_rail": small}, pairs


def fit_all(frames: dict[str, pl.DataFrame], seed: int):
    fits, floor, held = {}, {}, {}
    for name, frame in frames.items():
        fits[name] = fit(frame, seed, kinds=("free",), extra=EXTRA)
        floor[name] = floors(frame)
        held[name] = float(frame["held"].mean())
    return fits, floor, held


def counted(held: np.ndarray, p: np.ndarray, **labels) -> pl.DataFrame:
    return aggregate(held, p).with_columns(**{k: pl.lit(v) for k, v in labels.items()})


def score_day(fits: dict, floor: dict, frame: pl.DataFrame, day: date) -> list[pl.DataFrame]:
    parts = []
    for h in HORIZONS:
        base = live_view(frame.filter(pl.col(f"live_ok_{h}")))
        stamp = {"day": day, "minutes": h}

        listed = at_walk(base, walk_expr("listed"))
        held = listed["held"].to_numpy()
        scores = {
            "feed": listed[f"feed_{h}"].to_numpy(),
            "walk": running_max(fits["walk"], listed, "free", h, floor["walk"][h]),
        }
        pairs = listed["pair"].to_numpy()
        for name, p in scores.items():
            parts.append(counted(held, p, model=name, walk="listed", pair="all", **stamp))
            for pair in np.unique(pairs):
                keep = pairs == pair
                parts.append(
                    counted(held[keep], p[keep], model=name, walk="listed", pair=pair, **stamp)
                )

        rail = base.filter(pl.col("rail"))
        if rail.is_empty():
            continue
        for w in FIXED_WALKS:
            view = at_walk(rail, walk_expr(w))
            held = view["held"].to_numpy()
            scores = {"feed": view[f"feed_{h}"].to_numpy()}
            for name in RAIL_MODELS[1:]:
                scores[name] = running_max(fits[name], view, "free", h, floor[name][h])
            for name, p in scores.items():
                parts.append(counted(held, p, model=name, walk=str(w), pair="rail", **stamp))
    return parts


def labelled(frame: pl.DataFrame) -> pl.DataFrame:
    return frame.with_columns(pair=pair_label(), rail=is_rail())


def picked(days_table: pl.DataFrame, model: str, walk: str, pair: str, h: int) -> pl.DataFrame:
    return days_table.filter(
        (pl.col("model") == model)
        & (pl.col("walk") == walk)
        & (pl.col("pair") == pair)
        & (pl.col("minutes") == h)
    )


def brier_of(days_table: pl.DataFrame, model: str, walk: str, pair: str, h: int) -> float:
    rows = picked(days_table, model, walk, pair, h)
    total = rows["rows"].sum()
    return rows["sse"].sum() / total if total else float("nan")


def keyed(days_table: pl.DataFrame) -> pl.DataFrame:
    return days_table.with_columns(
        model=pl.col("model") + " at " + pl.col("walk") + " on " + pl.col("pair"),
        seed=pl.lit(0),
    )


def reliability_rows(days_table, model: str, walk: str, pair: str, h: int) -> pl.DataFrame:
    return (
        picked(days_table, model, walk, pair, h)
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


def largest_gap(rel: pl.DataFrame, min_rows: int) -> tuple[float, float]:
    kept = rel.filter(pl.col("rows") >= min_rows)
    if kept.is_empty():
        return float("nan"), float("nan")
    worst = kept.row(int(kept["gap"].abs().arg_max()), named=True)
    return worst["gap"], worst["group"]


class Differences:
    def __init__(self, days_table: pl.DataFrame, count: int, seed: int):
        self.table = keyed(days_table)
        self.n_days = self.table["day"].n_unique()
        self.boot = draws(1, self.n_days, count, seed)
        self.whole = (np.array([0]), np.arange(self.n_days)[None, :])

    def row(self, a: str, b: str, walk: str, pair: str, h: int) -> dict:
        first = (f"{a} at {walk} on {pair}", h)
        second = (f"{b} at {walk} on {pair}", h)
        low, high = interval(brier_diff(self.table, first, second, *self.boot))
        days_lower = sum(
            int(brier_diff(self.table, first, second, np.array([0]), np.array([[i]]))[0] < 0)
            for i in range(self.n_days)
        )
        return {
            "difference": brier_diff(self.table, first, second, *self.whole)[0],
            "low": low,
            "high": high,
            "days_first_lower": days_lower,
        }


def shares(counts: pl.DataFrame) -> pl.DataFrame:
    return counts.with_columns(share=pl.col("rows") / pl.col("rows").sum())


def report(days_table: pl.DataFrame, train_pairs: pl.DataFrame, count: int, seed: int) -> str:
    diffs = Differences(days_table, count, seed)
    walks = [str(w) for w in FIXED_WALKS]
    parts = []

    test_pairs = (
        days_table.filter(
            (pl.col("model") == "feed")
            & (pl.col("walk") == "listed")
            & (pl.col("minutes") == 5)
            & (pl.col("pair") != "all")
        )
        .group_by("pair")
        .agg(pl.col("rows", "held").sum())
    )
    both = (
        shares(train_pairs)
        .select("pair", train_share="share")
        .join(
            shares(test_pairs).select(
                "pair",
                test_rows="rows",
                test_share="share",
                test_held=pl.col("held") / pl.col("rows"),
            ),
            on="pair",
            how="full",
            coalesce=True,
        )
        .sort("test_rows", descending=True, nulls_last=True)
    )
    with pl.Config(tbl_rows=-1, float_precision=4):
        parts += ["Rows per mode pair (test rows and held at 5 minutes)", str(both)]

    briers = [
        {
            "minutes": h,
            "rider_walk": walk,
            **{m: f"{brier_of(days_table, m, walk, 'rail', h):.6f}" for m in RAIL_MODELS},
        }
        for h in HORIZONS
        for walk in walks
    ]
    parts += ["", "Brier score on rail (S-Bahn and U-Bahn to S-Bahn and U-Bahn)", table(briers)]

    gains = []
    for h in HORIZONS:
        for walk in walks:
            feed = brier_of(days_table, "feed", walk, "rail", h)
            walk_model = brier_of(days_table, "walk", walk, "rail", h)
            gains.append(
                {"minutes": h, "rider_walk": walk, "gain": f"{(feed - walk_model) / feed:.4f}"}
            )
    parts += ["", "Rail: walk model's gain over the feed, as a share of the feed's score"]
    parts.append(table(gains))

    rows = []
    for name, a, b in (
        ("feed minus walk model", "feed", "walk"),
        ("walk model minus rail model", "walk", "rail"),
        ("walk model minus small rail model", "walk", "small_rail"),
        ("small rail model minus rail model", "small_rail", "rail"),
    ):
        for walk in walks:
            for h in HORIZONS:
                d = diffs.row(a, b, walk, "rail", h)
                rows.append(
                    {
                        "comparison": name,
                        "rider_walk": walk,
                        "minutes": h,
                        "difference": f"{d['difference']:.6f}",
                        "low": f"{d['low']:.6f}",
                        "high": f"{d['high']:.6f}",
                        "days_first_lower": d["days_first_lower"],
                    }
                )
    with pl.Config(tbl_rows=-1, fmt_str_lengths=60):
        parts += ["", f"Rail: Brier differences; interval from {count} draws of days"]
        parts.append(table(rows))

    gaps = []
    for m in RAIL_MODELS[1:]:
        for walk in walks:
            row = {"model": m, "rider_walk": walk}
            for h in HORIZONS:
                gap, group = largest_gap(
                    reliability_rows(days_table, m, walk, "rail", h), MIN_GROUP_ROWS["rail"]
                )
                row[f"largest_gap_{h}"] = f"{gap:.2f}"
                row[f"group_{h}"] = group
            gaps.append(row)
    with pl.Config(tbl_rows=-1):
        parts += [
            "",
            "Rail: largest reliability gap in points (share held minus predicted), "
            f"groups with at least {MIN_GROUP_ROWS['rail']} rows",
            table(gaps),
        ]
    for m in ("walk", "rail"):
        for h in HORIZONS:
            with pl.Config(tbl_rows=-1, float_precision=4):
                parts += ["", f"Rail: reliability, {m} model at 180 seconds, {h} minutes"]
                parts.append(str(reliability_rows(days_table, m, "180", "rail", h)))

    big = sorted(test_pairs.filter(pl.col("rows") >= MIN_PAIR_ROWS)["pair"].to_list())
    per_pair = []
    for pair in ["all", *big]:
        for h in HORIZONS:
            feed = brier_of(days_table, "feed", "listed", pair, h)
            walk_model = brier_of(days_table, "walk", "listed", pair, h)
            d = diffs.row("feed", "walk", "listed", pair, h)
            gap, group = largest_gap(
                reliability_rows(days_table, "walk", "listed", pair, h), MIN_GROUP_ROWS["pair"]
            )
            per_pair.append(
                {
                    "pair": pair,
                    "minutes": h,
                    "feed": f"{feed:.6f}",
                    "walk": f"{walk_model:.6f}",
                    "gain": f"{(feed - walk_model) / feed:.4f}",
                    "low": f"{d['low']:.6f}",
                    "high": f"{d['high']:.6f}",
                    "days_feed_lower": d["days_first_lower"],
                    "largest_gap": f"{gap:.2f}",
                    "group": group,
                }
            )
    with pl.Config(tbl_rows=-1, fmt_str_lengths=40):
        parts += [
            "",
            f"Per mode pair with at least {MIN_PAIR_ROWS} test rows at 5 minutes, listed walk; "
            "low and high bound feed minus walk model; largest gap over groups with at least "
            f"{MIN_GROUP_ROWS['pair']} rows",
            table(per_pair),
        ]
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Score the model on rail and per mode pair.")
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
    frames, train_pairs = training_frames(
        args.data, train_days, args.history_days, args.train_rows, args.seed
    )
    fits, floor, held = fit_all(frames, args.seed)
    print(f"Training days {train_days[0]} to {train_days[-1]}")
    for name, fitted in fits.items():
        rounds = ", ".join(str(fitted["models"][("free", h)].n_iter_) for h in HORIZONS)
        print(
            f"{name}: {frames[name].height} rows, held {held[name]:.4f}, rounds {rounds}, "
            "floors " + ", ".join(f"{floor[name][h]:.0f}" for h in HORIZONS) + " s"
        )
    del frames
    print("Test days " + ", ".join(d.isoformat() for d in test_days))
    print()

    parts = []
    for d in test_days:
        parts += score_day(fits, floor, labelled(day_frame(args.data, d, args.history_days)), d)
    days_table = (
        pl.concat(parts)
        .select("model", "walk", "pair", "day", "minutes", "tenth", "rows", "sum_p", "held", "sse")
        .sort("model", "walk", "pair", "day", "minutes", "tenth")
    )
    args.days_table.parent.mkdir(parents=True, exist_ok=True)
    days_table.write_csv(args.days_table)
    print(report(days_table, train_pairs, args.draws, args.seed), end="")


if __name__ == "__main__":
    main()
