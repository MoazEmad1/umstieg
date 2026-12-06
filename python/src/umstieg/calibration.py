import argparse
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl
from sklearn.isotonic import IsotonicRegression

from umstieg.baselines import (
    HORIZONS,
    brier,
    caught,
    days_between,
    false_comfort,
    reliability,
    table,
)
from umstieg.model import fit, log_loss, predict, training_sample, with_history


def calibrator(p: np.ndarray, held: np.ndarray) -> IsotonicRegression:
    return IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip").fit(p, held)


def raw_predictions(fitted: dict, frame: pl.DataFrame) -> pl.DataFrame:
    out = frame.select("held")
    for h in HORIZONS:
        out = out.with_columns(pl.Series(f"boosting_{h}", predict(fitted, frame, "boosting", h)))
    return out


def fit_calibrators(raw: pl.DataFrame) -> dict[int, IsotonicRegression]:
    held = raw["held"].cast(pl.Float64).to_numpy()
    return {h: calibrator(raw[f"boosting_{h}"].to_numpy(), held) for h in HORIZONS}


def score_day(
    fitted: dict, calibrators: dict, reference: dict, frame: pl.DataFrame
) -> pl.DataFrame:
    out = frame.select("held", "day_type", "base_rate", "history", *[f"feed_{h}" for h in HORIZONS])
    for h in HORIZONS:
        p = predict(fitted, frame, "boosting", h)
        out = out.with_columns(
            pl.Series(f"boosting_{h}", p),
            pl.Series(f"calibrated_{h}", calibrators[h].predict(p)),
            pl.Series(f"reference_{h}", predict(reference, frame, "boosting", h)),
        )
    return out


NAMES = ("feed", "boosting", "calibrated", "reference")


def summary(frame: pl.DataFrame) -> list[dict]:
    rows = [
        {"scorer": name, "minutes": "-", "column": column}
        for name, column in (("base rate", "base_rate"), ("history", "history"))
    ]
    rows += [
        {"scorer": name, "minutes": str(h), "column": f"{name}_{h}"}
        for h in HORIZONS
        for name in NAMES
    ]
    return [
        {
            "scorer": r["scorer"],
            "minutes": r["minutes"],
            "brier": brier(frame, r["column"]),
            "log_loss": None if r["scorer"] == "feed" else log_loss(frame, r["column"]),
            "caught": caught(frame, r["column"]),
            "false_comfort": false_comfort(frame, r["column"]),
        }
        for r in rows
    ]


def reliability_table(frame: pl.DataFrame, column: str) -> str:
    with pl.Config(tbl_rows=-1, float_precision=4):
        return str(reliability(frame, column))


def report(raw_calibration: pl.DataFrame, scored: pl.DataFrame) -> str:
    parts = [f"Calibration days: {raw_calibration.height} rows"]
    for h in HORIZONS:
        parts += ["", f"Reliability on the calibration days, boosting at {h} minutes"]
        parts.append(reliability_table(raw_calibration, f"boosting_{h}"))

    parts += ["", f"All test rows: {scored.height}, missed {1 - scored['held'].mean():.4f}"]
    parts.append(table(summary(scored)))
    for (kind,), group in sorted(scored.group_by("day_type"), key=lambda x: x[0]):
        parts += ["", f"{kind}: {group.height} rows", table(summary(group))]

    for h in HORIZONS:
        for name in ("boosting", "calibrated", "reference"):
            parts += ["", f"Reliability on the test days, {name} at {h} minutes"]
            parts.append(reliability_table(scored, f"{name}_{h}"))
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Calibrate the transfer model.")
    parser.add_argument("first_train_day", type=date.fromisoformat)
    parser.add_argument("last_train_day", type=date.fromisoformat)
    parser.add_argument("last_calibration_day", type=date.fromisoformat)
    parser.add_argument("last_test_day", type=date.fromisoformat)
    parser.add_argument("--history-days", type=int, default=7)
    parser.add_argument("--train-rows", type=int, default=4_000_000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--data", type=Path, default=Path("../data/datasets/transfers"))
    args = parser.parse_args(argv)
    if not args.last_train_day < args.last_calibration_day < args.last_test_day:
        parser.error("training, calibration and test days must follow each other")

    one = date.resolution
    train_days = days_between(args.first_train_day, args.last_train_day)
    calibration_days = days_between(args.last_train_day + one, args.last_calibration_day)
    test_days = days_between(args.last_calibration_day + one, args.last_test_day)

    sample = training_sample(args.data, train_days, args.history_days, args.train_rows, args.seed)
    fitted = fit(sample, args.seed, kinds=("boosting",))
    del sample
    reference_days = days_between(args.first_train_day, args.last_calibration_day)
    sample = training_sample(
        args.data, reference_days, args.history_days, args.train_rows, args.seed
    )
    reference = fit(sample, args.seed, kinds=("boosting",))
    del sample

    raw_calibration = pl.concat(
        [
            raw_predictions(fitted, with_history(args.data, d, args.history_days))
            for d in calibration_days
        ]
    )
    calibrators = fit_calibrators(raw_calibration)
    scored = pl.concat(
        [
            score_day(fitted, calibrators, reference, with_history(args.data, d, args.history_days))
            for d in test_days
        ]
    )

    print(f"Training days {train_days[0]} to {train_days[-1]}")
    print(f"Calibration days {calibration_days[0]} to {calibration_days[-1]}")
    print(f"Reference model trained on {reference_days[0]} to {reference_days[-1]}")
    print(f"Test days {test_days[0]} to {test_days[-1]}")
    for h in HORIZONS:
        print(
            f"Boosting iterations at {h} minutes: {fitted['models'][('boosting', h)].n_iter_}, "
            f"reference {reference['models'][('boosting', h)].n_iter_}"
        )
    print()
    print(report(raw_calibration, scored), end="")


if __name__ == "__main__":
    main()
