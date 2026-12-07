from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from umstieg.baselines import HORIZONS, days_between
from umstieg.constraints import repaired, shifted
from umstieg.model import fit, predict, sample_fraction, split_day, training_sample, with_history

data = Path("../data/datasets/transfers")
train_days = days_between(date(2026, 11, 18), date(2026, 11, 24))
test_days = days_between(date(2026, 11, 25), date(2026, 12, 1))

sample = training_sample(data, train_days, 7, 4_000_000, 0)
fitted = fit(sample, 0, kinds=("free",))
for h in HORIZONS:
    from_plan = sample.filter(~pl.col(f"a_from_feed_{h}") & ~pl.col(f"b_from_feed_{h}"))
    differ = from_plan.filter(
        pl.col(f"forecast_gap_{h}") - pl.col("min_transfer_time") != pl.col("slack")
    )
    print(
        f"{h} min: training rows with both times from the plan {from_plan.height}, "
        f"of which forecast slack differs from planned slack {differ.height}"
    )
del sample

fraction = sample_fraction(data, test_days, 1_000_000)
probe = pl.concat(
    [split_day(with_history(data, d, 7), fraction, i)[0] for i, d in enumerate(test_days)],
    how="vertical_relaxed",
)
held = probe["held"].cast(pl.Float64).to_numpy()
print(f"Probe rows {probe.height}")

for h in HORIZONS:
    free = predict(fitted, probe, "free", h)
    fixed = repaired(fitted, probe, "free", h)
    print(
        f"{h} min: Brier free {np.mean((free - held) ** 2):.6f}, "
        f"repaired {np.mean((fixed - held) ** 2):.6f}"
    )
    from_plan = (~probe[f"a_from_feed_{h}"] & ~probe[f"b_from_feed_{h}"]).to_numpy()
    on_plan = (
        probe[f"forecast_gap_{h}"] - probe["min_transfer_time"] == probe["slack"]
    ).to_numpy()
    for seconds in (30, 60, 300):
        change = shifted(fitted, probe, "free", h, seconds) - free
        big = change < -0.5
        print(
            f"  +{seconds} s: down more than 1 point {np.mean(change < -0.01):.4f}, "
            f"down more than 50 points {big.sum()} rows, "
            f"of which both times from the plan {big[from_plan].sum()}, "
            f"forecast slack equal to planned slack {big[on_plan].sum()}"
        )
