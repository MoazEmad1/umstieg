import argparse
from datetime import date, timedelta
from pathlib import Path

import polars as pl

HORIZONS = (5, 10, 20)
CONNECTION = ["a_route_id", "from_stop_id", "b_route_id", "b_last_stop_id", "to_stop_id"]
MIN_HISTORY = 20


def day_type(day: date) -> str:
    return {5: "saturday", 6: "sunday"}.get(day.weekday(), "weekday")


def load(data_dir: Path, days: list[date], columns: list[str] | None = None) -> pl.DataFrame:
    frames = []
    for day in days:
        path = data_dir / f"{day.isoformat()}.parquet"
        frames.append(
            pl.read_parquet(path, columns=columns).with_columns(
                day=pl.lit(day), day_type=pl.lit(day_type(day))
            )
        )
    return pl.concat(frames, how="vertical_relaxed")


def predict_day(rows: pl.DataFrame, day: date, history_days: int) -> pl.DataFrame:
    test = rows.filter(pl.col("day") == day)
    history = rows.filter(
        pl.col("day").is_between(day - timedelta(days=history_days), day - timedelta(days=1))
    )
    return with_history(test, history_tables(history, day))


def history_tables(history: pl.DataFrame, day: date) -> dict:
    same_kind = history.filter(pl.col("day_type") == day_type(day))

    def share(frame: pl.DataFrame, keys: list[str], name: str) -> pl.DataFrame:
        return frame.group_by(keys).agg(
            pl.col("held").mean().alias(f"{name}_p"), pl.len().alias(f"{name}_n")
        )

    return {
        "kind": share(same_kind, CONNECTION, "kind"),
        "any": share(history, CONNECTION, "any"),
        "slack": share(
            history.with_columns(slack_min=pl.col("slack") // 60),
            ["a_mode", "b_mode", "slack_min"],
            "slack",
        ),
        "base_rate": same_kind["held"].mean() if same_kind.height else None,
    }


def with_history(test: pl.DataFrame, tables: dict) -> pl.DataFrame:
    out = (
        test.with_columns(slack_min=pl.col("slack") // 60)
        .join(tables["kind"], on=CONNECTION, how="left", nulls_equal=True)
        .join(tables["any"], on=CONNECTION, how="left", nulls_equal=True)
        .join(tables["slack"], on=["a_mode", "b_mode", "slack_min"], how="left", nulls_equal=True)
        .with_columns(base_rate=pl.lit(tables["base_rate"], dtype=pl.Float64))
    )
    kind_ok = pl.col("kind_n").fill_null(0) >= MIN_HISTORY
    any_ok = pl.col("any_n").fill_null(0) >= MIN_HISTORY
    slack_ok = pl.col("slack_n").fill_null(0) > 0
    out = out.with_columns(
        history=pl.when(kind_ok)
        .then(pl.col("kind_p"))
        .when(any_ok)
        .then(pl.col("any_p"))
        .when(slack_ok)
        .then(pl.col("slack_p"))
        .otherwise(pl.col("base_rate")),
        history_n=pl.when(kind_ok)
        .then(pl.col("kind_n"))
        .when(any_ok)
        .then(pl.col("any_n"))
        .when(slack_ok)
        .then(pl.col("slack_n"))
        .otherwise(0)
        .cast(pl.Int64),
        history_level=pl.when(kind_ok)
        .then(pl.lit("connection, same kind of day"))
        .when(any_ok)
        .then(pl.lit("connection, any day"))
        .when(slack_ok)
        .then(pl.lit("modes and slack"))
        .otherwise(pl.lit("base rate")),
    )
    for h in HORIZONS:
        out = out.with_columns(
            (pl.col(f"forecast_gap_{h}") >= pl.col("min_transfer_time"))
            .cast(pl.Float64)
            .alias(f"feed_{h}")
        )
    return out.drop("kind_p", "kind_n", "any_p", "any_n", "slack_p", "slack_n", "slack_min")


def brier(frame: pl.DataFrame, column: str) -> float:
    return frame.select(((pl.col(column) - pl.col("held").cast(pl.Float64)) ** 2).mean()).item()


def caught(frame: pl.DataFrame, column: str) -> float:
    missed = frame.filter(~pl.col("held"))
    return missed.select((pl.col(column) < 0.5).mean()).item()


def false_comfort(frame: pl.DataFrame, column: str) -> float:
    said_held = frame.filter(pl.col(column) >= 0.5)
    return said_held.select((~pl.col("held")).mean()).item()


def reliability(frame: pl.DataFrame, column: str) -> pl.DataFrame:
    return (
        frame.with_columns(group=(pl.col(column) * 10).floor().clip(0, 9) / 10)
        .group_by("group")
        .agg(
            pl.len().alias("rows"),
            pl.col(column).mean().alias("predicted"),
            pl.col("held").mean().alias("held"),
        )
        .sort("group")
    )


def summary(frame: pl.DataFrame) -> dict[str, float]:
    out = {"rows": frame.height, "missed": 1 - frame["held"].mean()}
    out["brier_base_rate"] = brier(frame, "base_rate")
    out["brier_history"] = brier(frame, "history")
    for h in HORIZONS:
        out[f"brier_feed_{h}"] = brier(frame, f"feed_{h}")
        out[f"caught_feed_{h}"] = caught(frame, f"feed_{h}")
        out[f"false_comfort_feed_{h}"] = false_comfort(frame, f"feed_{h}")
    return out


def table(rows: list[dict]) -> str:
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=400, float_precision=4):
        return str(pl.DataFrame(rows))


def report(predictions: pl.DataFrame, min_pair_rows: int = 10_000) -> str:
    parts = ["All test rows", table([summary(predictions)])]

    parts += ["", "By kind of day"]
    parts.append(
        table(
            [
                {"day_type": k, **summary(g)}
                for (k,), g in sorted(predictions.group_by("day_type"), key=lambda x: x[0])
            ]
        )
    )

    parts += ["", f"By mode pair, pairs with at least {min_pair_rows} test rows"]
    pairs = [
        {"a_mode": a, "b_mode": b, **summary(g)}
        for (a, b), g in predictions.group_by("a_mode", "b_mode")
        if g.height >= min_pair_rows
    ]
    parts.append(table(sorted(pairs, key=lambda r: -r["rows"])))

    parts += ["", "History reliability"]
    with pl.Config(tbl_rows=-1, float_precision=4):
        parts.append(str(reliability(predictions, "history")))

    parts += ["", "Where history came from"]
    levels = (
        predictions.group_by("history_level")
        .agg(pl.len().alias("rows"))
        .with_columns(share=pl.col("rows") / predictions.height)
        .sort("rows", descending=True)
    )
    with pl.Config(tbl_rows=-1, float_precision=4):
        parts.append(str(levels))
    return "\n".join(parts) + "\n"


def days_between(first: date, last: date) -> list[date]:
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Score the transfer baselines.")
    parser.add_argument("first_test_day", type=date.fromisoformat)
    parser.add_argument("last_test_day", type=date.fromisoformat)
    parser.add_argument("--history-days", type=int, default=7)
    parser.add_argument("--data", type=Path, default=Path("../data/datasets/transfers"))
    args = parser.parse_args(argv)

    test_days = days_between(args.first_test_day, args.last_test_day)
    all_days = days_between(
        args.first_test_day - timedelta(days=args.history_days), args.last_test_day
    )
    rows = load(args.data, all_days)
    predictions = pl.concat([predict_day(rows, d, args.history_days) for d in test_days])
    print(
        f"Test days {test_days[0]} to {test_days[-1]}, {args.history_days} days of history each\n"
    )
    print(report(predictions), end="")


if __name__ == "__main__":
    main()
