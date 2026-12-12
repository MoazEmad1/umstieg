from datetime import date
from pathlib import Path

import polars as pl

from umstieg.baselines import days_between

data = Path("../data/datasets/transfers")
days = days_between(date(2026, 11, 14), date(2026, 11, 17)) + days_between(
    date(2026, 11, 25), date(2026, 12, 2)
)
columns = ["held", "min_transfer_time"] + [
    f"{c}_{h}"
    for h in (5, 10, 20)
    for c in ("forecast_gap", "forecast_gap_live", "live_ok", "live_lead")
]
frame = pl.concat([pl.read_parquet(data / f"{d}.parquet", columns=columns) for d in days])

for h in (5, 10, 20):
    rows = frame.filter(pl.col(f"live_ok_{h}")).with_columns(
        shift=h * 60 - pl.col(f"live_lead_{h}"),
        wrong_old=(
            (pl.col(f"forecast_gap_{h}") >= pl.col("min_transfer_time")) != pl.col("held")
        ).cast(pl.Int64),
        wrong_live=(
            (pl.col(f"forecast_gap_live_{h}") >= pl.col("min_transfer_time")) != pl.col("held")
        ).cast(pl.Int64),
    )
    total = rows.height
    rows = rows.with_columns(
        kind=pl.when(pl.col("shift") > 0)
        .then(pl.lit("later"))
        .when(pl.col("shift") < 0)
        .then(pl.lit("earlier"))
        .otherwise(pl.lit("same")),
        bucket=pl.when(pl.col("shift") > 0)
        .then(pl.lit("a later, any"))
        .when(pl.col("shift") == 0)
        .then(pl.lit("b same"))
        .when(pl.col("shift") > -120)
        .then(pl.lit("c earlier, under 2 min"))
        .when(pl.col("shift") > -300)
        .then(pl.lit("d earlier, 2 to 5 min"))
        .when(pl.col("shift") > -600)
        .then(pl.lit("e earlier, 5 to 10 min"))
        .otherwise(pl.lit("f earlier, 10 min or more")),
    )
    summary = (
        rows.group_by("bucket")
        .agg(
            rows=pl.len(),
            missed=(~pl.col("held")).sum(),
            wrong_old=pl.col("wrong_old").sum(),
            wrong_live=pl.col("wrong_live").sum(),
        )
        .with_columns(
            row_share=(pl.col("rows") / total).round(4),
            missed_share=(pl.col("missed") / rows["held"].not_().sum()).round(4),
            brier_change=((pl.col("wrong_live") - pl.col("wrong_old")) / total).round(6),
        )
        .sort("bucket")
    )
    change = (rows["wrong_live"].sum() - rows["wrong_old"].sum()) / total
    print(f"{h} min: {total} rows, feed Brier change {change:.6f}")
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=200, fmt_str_lengths=40):
        print(summary)
    print()
