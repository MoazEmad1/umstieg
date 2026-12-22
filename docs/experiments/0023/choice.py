from datetime import date
from pathlib import Path

import polars as pl

from umstieg.baselines import HORIZONS, days_between
from umstieg.feedtable import LIMIT, MIN_ROWS, read_day
from umstieg.modes import is_rail

data = Path("../data/datasets/transfers")
fit_days = days_between(date(2026, 11, 18), date(2026, 11, 22))
score_days = days_between(date(2026, 11, 23), date(2026, 11, 24))
forms = {
    "time left": [],
    "+ modes": ["a_mode", "b_mode"],
    "+ in feed": ["a_live", "b_live"],
    "+ modes + in feed": ["a_mode", "b_mode", "a_live", "b_live"],
}


def rows(days: list[date], h: int) -> pl.DataFrame:
    return pl.concat(
        [
            read_day(data, d)
            .filter(pl.col(f"live_ok_{h}"))
            .select(
                pl.col("held").cast(pl.Float64),
                rail=is_rail().fill_null(False),
                left=(pl.col(f"forecast_gap_live_{h}") - pl.col("min_transfer_time")).clip(
                    -LIMIT, LIMIT
                ),
                a_mode=pl.col("a_mode").fill_null("none"),
                b_mode=pl.col("b_mode").fill_null("none"),
                a_live=pl.col(f"a_from_feed_live_{h}"),
                b_live=pl.col(f"b_from_feed_live_{h}"),
            )
            for d in days
        ]
    )


print("Tables from 18 to 22 November, Brier score on 23 and 24 November")
for h in HORIZONS:
    fitted, scored = rows(fit_days, h), rows(score_days, h)
    for step in (15, 30, 60):
        cell = (pl.col("left") / step).floor().alias("cell")
        fit, score = fitted.with_columns(cell), scored.with_columns(cell)
        alone = fit.group_by("cell").agg(alone=pl.col("held").mean())
        for name, extra in forms.items():
            keys = ["cell", *extra]
            shares = (
                fit.group_by(keys)
                .agg(p=pl.col("held").mean(), n=pl.len())
                .filter(pl.col("n") >= MIN_ROWS)
            )
            sq = (pl.coalesce("p", "alone") - pl.col("held")) ** 2
            out = score.join(alone, on="cell", how="left").join(shares, on=keys, how="left")
            every, rail = out.select(sq.mean()).item(), out.filter("rail").select(sq.mean()).item()
            print(f"{h:2} min  {step} s  {name:18} all {every:.5f}  rail {rail:.5f}")
