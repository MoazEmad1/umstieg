import argparse
from datetime import date
from pathlib import Path

import numpy as np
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

KINDS = ("boosting", "free", "no_forecast_slack", "no_slack", "no_history")
STEPS = (30, 60, 120, 300)


def shifted(fitted: dict, frame: pl.DataFrame, kind: str, h: int, seconds: int) -> np.ndarray:
    moved = frame.with_columns(pl.col(f"forecast_gap_{h}") + seconds)
    return predict(fitted, moved, kind, h)


def repaired(
    fitted: dict, frame: pl.DataFrame, kind: str, h: int, back: int = 300, step: int = 30
) -> np.ndarray:
    out = predict(fitted, frame, kind, h)
    for seconds in range(step, back + step, step):
        out = np.maximum(out, shifted(fitted, frame, kind, h, -seconds))
    return out


def drops(fitted: dict, frame: pl.DataFrame, kind: str, h: int) -> list[dict]:
    base = predict(fitted, frame, kind, h)
    rows = []
    for seconds in STEPS:
        change = shifted(fitted, frame, kind, h, seconds) - base
        rows.append(
            {
                "minutes": h,
                "added_seconds": seconds,
                "rows": len(change),
                "share_down_over_1_point": float(np.mean(change < -0.01)),
                "largest_drop": float(-change.min()),
            }
        )
    return rows


def scored(fitted: dict, frame: pl.DataFrame) -> pl.DataFrame:
    out = frame.select("held")
    for kind in KINDS:
        for h in HORIZONS:
            out = out.with_columns(
                pl.Series(f"{kind}_{h}", predict(fitted, frame, kind, h), dtype=pl.Float32)
            )
    return out


def probed(fitted: dict, frame: pl.DataFrame) -> pl.DataFrame:
    out = frame.select("held")
    for h in HORIZONS:
        out = out.with_columns(
            pl.Series(f"free_{h}", predict(fitted, frame, "free", h), dtype=pl.Float32),
            pl.Series(f"repaired_{h}", repaired(fitted, frame, "free", h), dtype=pl.Float32),
        )
    return out


def reliability_table(frame: pl.DataFrame, column: str) -> str:
    with pl.Config(tbl_rows=-1, float_precision=4):
        return str(reliability(frame, column))


def report(test: pl.DataFrame, probe: pl.DataFrame, drop_rows: list[dict]) -> str:
    parts = [f"Test rows: {test.height}"]
    parts.append(
        table(
            [
                {
                    "version": kind,
                    "minutes": h,
                    "brier": brier(test, f"{kind}_{h}"),
                    "log_loss": log_loss(test, f"{kind}_{h}"),
                    **{f"gap_0.4_{k}": v for k, v in gap(test, f"{kind}_{h}").items()},
                }
                for kind in KINDS
                for h in HORIZONS
            ]
        )
    )

    parts += ["", f"Probe rows: {probe.height}", "Free model, change when forecast slack grows"]
    parts.append(table(drop_rows))
    parts += ["", "Free and repaired on the probe rows"]
    parts.append(
        table(
            [
                {
                    "version": kind,
                    "minutes": h,
                    "brier": brier(probe, f"{kind}_{h}"),
                    "log_loss": log_loss(probe, f"{kind}_{h}"),
                }
                for kind in ("free", "repaired")
                for h in HORIZONS
            ]
        )
    )

    for kind in KINDS:
        for h in HORIZONS:
            parts += ["", f"Reliability, {kind} on test rows at {h} minutes"]
            parts.append(reliability_table(test, f"{kind}_{h}"))
    for kind in ("free", "repaired"):
        for h in HORIZONS:
            parts += ["", f"Reliability, {kind} on probe rows at {h} minutes"]
            parts.append(reliability_table(probe, f"{kind}_{h}"))
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Compare the monotonic constraints.")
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
    if args.last_train_day >= args.first_test_day:
        parser.error("training days must end before the first test day")

    train_days = days_between(args.first_train_day, args.last_train_day)
    test_days = days_between(args.first_test_day, args.last_test_day)

    sample = training_sample(args.data, train_days, args.history_days, args.train_rows, args.seed)
    fitted = fit(sample, args.seed, kinds=KINDS)
    print(f"Training days {train_days[0]} to {train_days[-1]}, {sample.height} sampled rows")
    print(f"Test days {test_days[0]} to {test_days[-1]}")
    for kind in KINDS:
        rounds = ", ".join(str(fitted["models"][(kind, h)].n_iter_) for h in HORIZONS)
        print(f"Rounds for {kind} at 5, 10 and 20 minutes: {rounds}")
    del sample

    fraction = sample_fraction(args.data, test_days, args.probe_rows)
    tests, probes = [], []
    for i, d in enumerate(test_days):
        frame = with_history(args.data, d, args.history_days)
        tests.append(scored(fitted, frame))
        probes.append(split_day(frame, fraction, args.seed + i)[0])
    test = pl.concat(tests)
    probe_frame = pl.concat(probes, how="vertical_relaxed")
    drop_rows = [r for h in HORIZONS for r in drops(fitted, probe_frame, "free", h)]
    probe = probed(fitted, probe_frame)

    print()
    print(report(test, probe, drop_rows), end="")


if __name__ == "__main__":
    main()
