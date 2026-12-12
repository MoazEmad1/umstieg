import argparse
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from umstieg.baselines import HORIZONS, brier, days_between, reliability, table
from umstieg.model import (
    NUMERIC,
    features,
    fit,
    log_loss,
    predict,
    sample_fraction,
    split_day,
    training_sample,
    with_history,
)

STEPS = (30, 60, 300)


def slack_cuts(model) -> list[float]:
    mapper = model._bin_mapper
    index = int(np.sum(mapper.is_categorical_)) + NUMERIC.index("forecast_slack")
    return list(mapper.bin_thresholds_[index])


def running_max(
    fitted: dict, frame: pl.DataFrame, kind: str, h: int, floor: float | None = None
) -> np.ndarray:
    model = fitted["models"][(kind, h)]
    x = fitted["encoder"].matrix(features(frame, h, fitted.get("extra", ())))
    cuts = slack_cuts(model)
    if floor is not None:
        x[:, 0] = np.maximum(x[:, 0], floor)
        cuts = [floor] + [c for c in cuts if c > floor]
    best = model.predict_proba(x)[:, 1]
    for cut in cuts:
        below = x[:, 0] > cut
        if not below.any():
            continue
        moved = x[below]
        moved[:, 0] = cut
        best[below] = np.maximum(best[below], model.predict_proba(moved)[:, 1])
    return best


def floors(sample: pl.DataFrame) -> dict[int, float]:
    return {
        h: float(
            sample.select(
                (pl.col(f"forecast_gap_{h}") - pl.col("min_transfer_time")).quantile(0.01)
            ).item()
        )
        for h in HORIZONS
    }


def versions(fitted: dict, frame: pl.DataFrame, h: int, floor: float) -> dict[str, np.ndarray]:
    return {
        "free": predict(fitted, frame, "free", h),
        "running_max": running_max(fitted, frame, "free", h),
        "floored": running_max(fitted, frame, "free", h, floor),
    }


def drops(fitted: dict, frame: pl.DataFrame, h: int, floor: float) -> list[dict]:
    base = versions(fitted, frame, h, floor)
    rows = []
    for seconds in STEPS:
        moved = frame.with_columns(pl.col(f"forecast_gap_{h}") + seconds)
        after = versions(fitted, moved, h, floor)
        for name, p in base.items():
            change = after[name] - p
            rows.append(
                {
                    "version": name,
                    "minutes": h,
                    "added_seconds": seconds,
                    "rows_down": int(np.sum(change < 0)),
                    "rows_down_over_1_point": int(np.sum(change < -0.01)),
                    "largest_drop": float(max(0.0, -change.min())),
                }
            )
    return rows


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Make the free model monotonic in forecast slack.")
    parser.add_argument("first_train_day", type=date.fromisoformat)
    parser.add_argument("last_train_day", type=date.fromisoformat)
    parser.add_argument("first_test_day", type=date.fromisoformat)
    parser.add_argument("last_test_day", type=date.fromisoformat)
    parser.add_argument("--history-days", type=int, default=7)
    parser.add_argument("--train-rows", type=int, default=4_000_000)
    parser.add_argument("--probe-rows", type=int, default=1_000_000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--data", type=Path, default=Path("../data/datasets/transfers"))
    args = parser.parse_args(argv)

    train_days = days_between(args.first_train_day, args.last_train_day)
    test_days = days_between(args.first_test_day, args.last_test_day)
    sample = training_sample(args.data, train_days, args.history_days, args.train_rows, args.seed)
    fitted = fit(sample, args.seed, kinds=("free",))
    floor = floors(sample)
    del sample

    fraction = sample_fraction(args.data, test_days, args.probe_rows)
    probe = pl.concat(
        [
            split_day(with_history(args.data, d, args.history_days), fraction, args.seed + i)[0]
            for i, d in enumerate(test_days)
        ],
        how="vertical_relaxed",
    )

    print(f"Training days {train_days[0]} to {train_days[-1]}")
    print(f"Test days {test_days[0]} to {test_days[-1]}")
    print(f"Probe rows: {probe.height}")
    for h in HORIZONS:
        rounds = fitted["models"][("free", h)].n_iter_
        print(f"Free model at {h} minutes: {rounds} rounds, floor {floor[h]:.0f} s")

    scores, drop_rows, tables = [], [], []
    for h in HORIZONS:
        scored = probe.select("held")
        for name, p in versions(fitted, probe, h, floor[h]).items():
            scored = scored.with_columns(pl.Series(name, p))
            scores.append(
                {
                    "version": name,
                    "minutes": h,
                    "brier": f"{brier(scored, name):.6f}",
                    "log_loss": f"{log_loss(scored, name):.6f}",
                }
            )
            with pl.Config(tbl_rows=-1, float_precision=4):
                tables += [
                    "",
                    f"Reliability, {name} at {h} minutes",
                    str(reliability(scored, name)),
                ]
        drop_rows += drops(fitted, probe, h, floor[h])

    print()
    print(table(scores))
    print()
    print("Change when forecast slack grows")
    print(table(drop_rows))
    print("\n".join(tables))


if __name__ == "__main__":
    main()
