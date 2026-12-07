import argparse
from datetime import date
from pathlib import Path

import polars as pl

from umstieg.baselines import HORIZONS, brier, days_between, reliability, table
from umstieg.model import (
    fit,
    log_loss,
    predict,
    sample_fraction,
    split_day,
    training_sample,
    with_history,
)
from umstieg.unseen import gap

KINDS = ("boosting", "free", "long")
GROUPS = ("sampled", "unsampled", "test")


def scored(fitted: dict, frame: pl.DataFrame, group: str) -> pl.DataFrame:
    out = frame.select("held").with_columns(group=pl.lit(group))
    for kind in KINDS:
        for h in HORIZONS:
            out = out.with_columns(
                pl.Series(f"{kind}_{h}", predict(fitted, frame, kind, h), dtype=pl.Float32)
            )
    return out


def report(frame: pl.DataFrame) -> str:
    by_group = {name: frame.filter(pl.col("group") == name) for name in GROUPS}
    parts = ["Scores by group"]
    parts.append(
        table(
            [
                {
                    "group": name,
                    "rows": g.height,
                    "version": kind,
                    "minutes": h,
                    "brier": brier(g, f"{kind}_{h}"),
                    "log_loss": log_loss(g, f"{kind}_{h}"),
                }
                for name, g in by_group.items()
                for kind in KINDS
                for h in HORIZONS
            ]
        )
    )

    parts += ["", "The 0.4 group"]
    parts.append(
        table(
            [
                {"group": name, "version": kind, "minutes": h, **gap(g, f"{kind}_{h}")}
                for name, g in by_group.items()
                for kind in KINDS
                for h in HORIZONS
            ]
        )
    )

    for name, g in by_group.items():
        for kind in KINDS:
            for h in HORIZONS:
                parts += ["", f"Reliability, {kind} on {name} rows at {h} minutes"]
                with pl.Config(tbl_rows=-1, float_precision=4):
                    parts.append(str(reliability(g, f"{kind}_{h}")))
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Fit the transfer model three ways.")
    parser.add_argument("first_train_day", type=date.fromisoformat)
    parser.add_argument("last_train_day", type=date.fromisoformat)
    parser.add_argument("first_test_day", type=date.fromisoformat)
    parser.add_argument("last_test_day", type=date.fromisoformat)
    parser.add_argument("--history-days", type=int, default=7)
    parser.add_argument("--train-rows", type=int, default=4_000_000)
    parser.add_argument("--rounds", type=int, default=3000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--data", type=Path, default=Path("../data/datasets/transfers"))
    args = parser.parse_args(argv)
    if args.last_train_day >= args.first_test_day:
        parser.error("training days must end before the first test day")

    train_days = days_between(args.first_train_day, args.last_train_day)
    test_days = days_between(args.first_test_day, args.last_test_day)

    sample = training_sample(args.data, train_days, args.history_days, args.train_rows, args.seed)
    fitted = fit(sample, args.seed, kinds=KINDS, rounds=args.rounds)
    print(f"Training days {train_days[0]} to {train_days[-1]}, {sample.height} sampled rows")
    print(f"Test days {test_days[0]} to {test_days[-1]}")
    for kind in KINDS:
        rounds = ", ".join(str(fitted["models"][(kind, h)].n_iter_) for h in HORIZONS)
        print(f"Rounds for {kind} at 5, 10 and 20 minutes: {rounds}")
    del sample

    fraction = sample_fraction(args.data, train_days, args.train_rows)
    parts = []
    for i, d in enumerate(train_days):
        sampled, rest = split_day(
            with_history(args.data, d, args.history_days), fraction, args.seed + i
        )
        parts += [scored(fitted, sampled, "sampled"), scored(fitted, rest, "unsampled")]
    for d in test_days:
        parts.append(scored(fitted, with_history(args.data, d, args.history_days), "test"))

    print()
    print(report(pl.concat(parts)), end="")


if __name__ == "__main__":
    main()
