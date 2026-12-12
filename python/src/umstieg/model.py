import argparse
import math
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from umstieg.baselines import (
    CONNECTION,
    HORIZONS,
    brier,
    caught,
    days_between,
    false_comfort,
    load,
    predict_day,
    reliability,
    table,
)

NUMERIC = [
    "forecast_slack",
    "slack",
    "min_transfer_time",
    "walk_from_timetable",
    "a_from_feed",
    "b_from_feed",
    "history",
    "history_n",
    "hour",
]
CATEGORICAL = ["a_mode", "b_mode", "day_type", "history_level"]
INCREASING = frozenset({"forecast_slack", "slack", "history"})
CONSTRAINED = {
    "boosting": INCREASING,
    "free": frozenset(),
    "no_forecast_slack": INCREASING - {"forecast_slack"},
    "no_slack": INCREASING - {"slack"},
    "no_history": INCREASING - {"history"},
}
SOURCE_COLUMNS = (
    CONNECTION
    + ["a_mode", "b_mode", "slack", "min_transfer_time", "walk_from_timetable", "hour", "held"]
    + [f"{c}_{h}" for h in HORIZONS for c in ("forecast_gap", "a_from_feed", "b_from_feed")]
)


def features(frame: pl.DataFrame, h: int, extra: tuple[str, ...] = ()) -> pl.DataFrame:
    return frame.select(
        (pl.col(f"forecast_gap_{h}") - pl.col("min_transfer_time")).alias("forecast_slack"),
        "slack",
        "min_transfer_time",
        pl.col("walk_from_timetable").cast(pl.Int8),
        pl.col(f"a_from_feed_{h}").cast(pl.Int8).alias("a_from_feed"),
        pl.col(f"b_from_feed_{h}").cast(pl.Int8).alias("b_from_feed"),
        "history",
        "history_n",
        "hour",
        *[pl.col(f"{c}_{h}").alias(c) for c in extra],
        *CATEGORICAL,
    )


class Encoder:
    def __init__(self, train: pl.DataFrame, extra: tuple[str, ...] = ()):
        self.numeric = NUMERIC + list(extra)
        self.vocab = {
            c: {v: i for i, v in enumerate(train[c].drop_nulls().unique().sort())}
            for c in CATEGORICAL
        }

    def matrix(self, frame: pl.DataFrame) -> np.ndarray:
        numeric = frame.select(pl.col(self.numeric).cast(pl.Float64)).to_numpy()
        codes = [
            frame[c]
            .replace_strict(self.vocab[c], default=None, return_dtype=pl.Float64)
            .fill_null(math.nan)
            .to_numpy()
            for c in CATEGORICAL
        ]
        return np.column_stack([numeric, *codes])


def boosting(
    seed: int,
    increasing: frozenset[str] = INCREASING,
    early_stopping: bool = True,
    rounds: int = 3000,
    extra: tuple[str, ...] = (),
) -> HistGradientBoostingClassifier:
    columns = NUMERIC + list(extra) + CATEGORICAL
    return HistGradientBoostingClassifier(
        categorical_features=[c in CATEGORICAL for c in columns],
        monotonic_cst=[1 if c in increasing else 0 for c in columns] if increasing else None,
        max_iter=rounds,
        early_stopping=early_stopping,
        random_state=seed,
    )


def logistic():
    numeric = list(range(len(NUMERIC)))
    categorical = list(range(len(NUMERIC), len(NUMERIC) + len(CATEGORICAL)))
    return make_pipeline(
        ColumnTransformer(
            [
                ("numeric", StandardScaler(), numeric),
                ("categorical", OneHotEncoder(handle_unknown="ignore"), categorical),
            ]
        ),
        LogisticRegression(max_iter=1000),
    )


def with_history(data_dir: Path, day: date, history_days: int) -> pl.DataFrame:
    window = days_between(day - timedelta(days=history_days), day)
    return predict_day(load(data_dir, window, SOURCE_COLUMNS), day, history_days)


def row_count(data_dir: Path, day: date) -> int:
    return (
        pl.scan_parquet(data_dir / f"{day.isoformat()}.parquet").select(pl.len()).collect().item()
    )


def sample_fraction(data_dir: Path, days: list[date], rows: int) -> float:
    total = sum(row_count(data_dir, d) for d in days)
    return min(1.0, rows / total)


def split_day(frame: pl.DataFrame, fraction: float, seed: int) -> tuple[pl.DataFrame, pl.DataFrame]:
    indexed = frame.with_row_index("row_index")
    sampled = indexed.sample(fraction=fraction, seed=seed)
    rest = indexed.join(sampled.select("row_index"), on="row_index", how="anti")
    return sampled.drop("row_index"), rest.drop("row_index")


def training_sample(
    data_dir: Path, days: list[date], history_days: int, rows: int, seed: int
) -> pl.DataFrame:
    fraction = sample_fraction(data_dir, days, rows)
    parts = [
        split_day(with_history(data_dir, d, history_days), fraction, seed + i)[0]
        for i, d in enumerate(days)
    ]
    return pl.concat(parts, how="vertical_relaxed")


def fit(
    train: pl.DataFrame,
    seed: int,
    kinds: tuple[str, ...] = ("logistic", "boosting"),
    rounds: int = 3000,
    extra: tuple[str, ...] = (),
) -> dict:
    if extra and "logistic" in kinds:
        raise ValueError("extra inputs are only supported for boosting")
    encoder = Encoder(train, extra)
    y = train["held"].to_numpy()

    def make(kind: str):
        if kind == "logistic":
            return logistic()
        if kind == "long":
            return boosting(seed, early_stopping=False, rounds=rounds, extra=extra)
        return boosting(seed, CONSTRAINED[kind], rounds=rounds, extra=extra)

    models = {}
    for h in HORIZONS:
        x = encoder.matrix(features(train, h, extra))
        for kind in kinds:
            models[(kind, h)] = make(kind).fit(x, y)
    return {"encoder": encoder, "models": models, "extra": extra}


def predict(fitted: dict, frame: pl.DataFrame, kind: str, h: int) -> np.ndarray:
    x = fitted["encoder"].matrix(features(frame, h, fitted.get("extra", ())))
    return fitted["models"][(kind, h)].predict_proba(x)[:, 1]


def score_day(fitted: dict, frame: pl.DataFrame) -> pl.DataFrame:
    out = frame.select(
        "held",
        "day_type",
        "a_mode",
        "b_mode",
        "base_rate",
        "history",
        *[f"feed_{h}" for h in HORIZONS],
    )
    for h in HORIZONS:
        x = fitted["encoder"].matrix(features(frame, h))
        for name in ("logistic", "boosting"):
            p = fitted["models"][(name, h)].predict_proba(x)[:, 1]
            out = out.with_columns(pl.Series(f"{name}_{h}", p))
    return out


def log_loss(frame: pl.DataFrame, column: str) -> float:
    p = pl.col(column).clip(1e-6, 1 - 1e-6)
    y = pl.col("held").cast(pl.Float64)
    return frame.select((-(y * p.log() + (1 - y) * (1 - p).log())).mean()).item()


def scorers() -> list[tuple[str, str, str]]:
    out = [("base rate", "-", "base_rate"), ("history", "-", "history")]
    for h in HORIZONS:
        for name in ("feed", "logistic", "boosting"):
            out.append((name, str(h), f"{name}_{h}"))
    return out


def summary(frame: pl.DataFrame) -> list[dict]:
    rows = []
    for name, h, column in scorers():
        rows.append(
            {
                "scorer": name,
                "minutes": h,
                "brier": brier(frame, column),
                "log_loss": None if name == "feed" else log_loss(frame, column),
                "caught": caught(frame, column),
                "false_comfort": false_comfort(frame, column),
            }
        )
    return rows


def report(scored: pl.DataFrame, min_pair_rows: int = 10_000) -> str:
    parts = [f"All test rows: {scored.height}, missed {1 - scored['held'].mean():.4f}"]
    parts.append(table(summary(scored)))

    for (kind,), group in sorted(scored.group_by("day_type"), key=lambda x: x[0]):
        parts += ["", f"{kind}: {group.height} rows", table(summary(group))]

    pairs = sorted(
        (
            (a, b, g)
            for (a, b), g in scored.group_by("a_mode", "b_mode")
            if g.height >= min_pair_rows
        ),
        key=lambda x: -x[2].height,
    )
    parts += ["", f"By mode pair, pairs with at least {min_pair_rows} test rows"]
    rows = [
        {"a_mode": a, "b_mode": b, "rows": g.height, **r} for a, b, g in pairs for r in summary(g)
    ]
    parts.append(table(rows))

    for h in HORIZONS:
        for name in ("logistic", "boosting"):
            parts += ["", f"Reliability, {name} at {h} minutes"]
            with pl.Config(tbl_rows=-1, float_precision=4):
                parts.append(str(reliability(scored, f"{name}_{h}")))
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Train and score the transfer models.")
    parser.add_argument("first_train_day", type=date.fromisoformat)
    parser.add_argument("last_train_day", type=date.fromisoformat)
    parser.add_argument("first_test_day", type=date.fromisoformat)
    parser.add_argument("last_test_day", type=date.fromisoformat)
    parser.add_argument("--history-days", type=int, default=7)
    parser.add_argument("--train-rows", type=int, default=4_000_000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--data", type=Path, default=Path("../data/datasets/transfers"))
    args = parser.parse_args(argv)
    if args.last_train_day >= args.first_test_day:
        parser.error("training days must end before the first test day")

    train_days = days_between(args.first_train_day, args.last_train_day)
    test_days = days_between(args.first_test_day, args.last_test_day)
    train = training_sample(args.data, train_days, args.history_days, args.train_rows, args.seed)
    fitted = fit(train, args.seed)
    scored = pl.concat(
        [score_day(fitted, with_history(args.data, d, args.history_days)) for d in test_days]
    )

    print(f"Training days {train_days[0]} to {train_days[-1]}, {train.height} sampled rows")
    print(f"Test days {test_days[0]} to {test_days[-1]}, {args.history_days} days of history each")
    for h in HORIZONS:
        print(f"Boosting iterations at {h} minutes: {fitted['models'][('boosting', h)].n_iter_}")
    print()
    print(report(scored), end="")


if __name__ == "__main__":
    main()
