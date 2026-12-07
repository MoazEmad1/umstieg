import argparse
from datetime import date
from pathlib import Path

import polars as pl

from umstieg.baselines import HORIZONS, brier, days_between, reliability, table
from umstieg.model import (
    fit,
    predict,
    sample_fraction,
    split_day,
    training_sample,
    with_history,
)

GROUPS = ("sampled", "unsampled", "left out")


def without(days: list[date], day: date) -> list[date]:
    return [d for d in days if d != day]


def scored(fitted: dict, frame: pl.DataFrame, group: str, day: date) -> pl.DataFrame:
    out = frame.select("held").with_columns(group=pl.lit(group), day=pl.lit(day))
    for h in HORIZONS:
        out = out.with_columns(pl.Series(f"boosting_{h}", predict(fitted, frame, "boosting", h)))
    return out


def gap(frame: pl.DataFrame, column: str, group: float = 0.4) -> dict:
    row = reliability(frame, column).filter((pl.col("group") - group).abs() < 1e-9)
    if row.is_empty():
        return {"rows": 0, "predicted": None, "held": None, "gap": None}
    r = row.row(0, named=True)
    return {
        "rows": r["rows"],
        "predicted": r["predicted"],
        "held": r["held"],
        "gap": r["held"] - r["predicted"],
    }


def report(frame: pl.DataFrame) -> str:
    by_group = {name: frame.filter(pl.col("group") == name) for name in GROUPS}
    parts = ["Brier score by group"]
    parts.append(
        table(
            [
                {"group": name, "rows": g.height, "missed": 1 - g["held"].mean()}
                | {f"brier_{h}": brier(g, f"boosting_{h}") for h in HORIZONS}
                for name, g in by_group.items()
            ]
        )
    )

    parts += ["", "The 0.4 group by group"]
    parts.append(
        table(
            [
                {"group": name, "minutes": h, **gap(g, f"boosting_{h}")}
                for name, g in by_group.items()
                for h in HORIZONS
            ]
        )
    )

    parts += ["", "The 0.4 group per left-out day"]
    left_out = by_group["left out"]
    parts.append(
        table(
            [
                {"day": str(d), "minutes": h, **gap(g, f"boosting_{h}")}
                for (d,), g in sorted(left_out.group_by("day"), key=lambda x: x[0])
                for h in HORIZONS
            ]
        )
    )

    for name, g in by_group.items():
        for h in HORIZONS:
            parts += ["", f"Reliability, {name} rows at {h} minutes"]
            with pl.Config(tbl_rows=-1, float_precision=4):
                parts.append(str(reliability(g, f"boosting_{h}")))
    return "\n".join(parts) + "\n"


def iterations(fitted: dict) -> str:
    return ", ".join(str(fitted["models"][("boosting", h)].n_iter_) for h in HORIZONS)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Score the transfer model on seen and unseen days."
    )
    parser.add_argument("first_day", type=date.fromisoformat)
    parser.add_argument("last_day", type=date.fromisoformat)
    parser.add_argument("--history-days", type=int, default=7)
    parser.add_argument("--train-rows", type=int, default=4_000_000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--data", type=Path, default=Path("../data/datasets/transfers"))
    args = parser.parse_args(argv)

    days = days_between(args.first_day, args.last_day)
    if len(days) < 2:
        parser.error("need at least two days")

    sample = training_sample(args.data, days, args.history_days, args.train_rows, args.seed)
    full = fit(sample, args.seed, kinds=("boosting",))
    print(f"Days {days[0]} to {days[-1]}, {sample.height} sampled rows")
    print(f"Model on all days, iterations at 5, 10 and 20 minutes: {iterations(full)}")
    del sample

    fraction = sample_fraction(args.data, days, args.train_rows)
    parts = []
    for i, d in enumerate(days):
        sampled, rest = split_day(
            with_history(args.data, d, args.history_days), fraction, args.seed + i
        )
        parts += [scored(full, sampled, "sampled", d), scored(full, rest, "unsampled", d)]

    for d in days:
        train_days = without(days, d)
        sample = training_sample(
            args.data, train_days, args.history_days, args.train_rows, args.seed
        )
        model = fit(sample, args.seed, kinds=("boosting",))
        del sample
        print(f"Model without {d}, iterations: {iterations(model)}")
        parts.append(scored(model, with_history(args.data, d, args.history_days), "left out", d))

    print()
    print(report(pl.concat(parts)), end="")


if __name__ == "__main__":
    main()
