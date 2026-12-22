from datetime import date
from pathlib import Path

import polars as pl

from umstieg import feedtable
from umstieg.baselines import days_between
from umstieg.engine import model
from umstieg.live import live_view
from umstieg.repair import running_max
from umstieg.walk import day_frame

data = Path("../data/datasets/transfers")
day = date(2026, 11, 26)
saved = model.load(Path("../data/engine"))
tables = feedtable.fit(data, days_between(date(2026, 11, 18), date(2026, 11, 24)), ("listed",))
frame = day_frame(data, day, 7).sample(400_000, seed=1)

print(f"{frame.height} random rows of {day}, model from commit {saved['facts']['commit'][:7]}")
for h in (5, 20):
    view = feedtable.view_at(live_view(frame.filter(pl.col(f"live_ok_{h}"))), "all", "listed")
    held = pl.col("held").cast(pl.Float64)
    scored = view.select("held", "history_level").with_columns(
        table=(pl.Series(feedtable.predict(tables, view, "listed", h)) - held) ** 2,
        model=(pl.Series(running_max(saved["fitted"], view, "free", h, saved["floor"][h])) - held)
        ** 2,
    )
    lead = (scored["table"] - scored["model"]).sum()
    print(f"\n{h} minutes")
    for r in (
        scored.group_by("history_level")
        .agg(
            rows=pl.len() / scored.height,
            table=pl.col("table").mean(),
            model=pl.col("model").mean(),
            of_lead=(pl.col("table") - pl.col("model")).sum() / lead,
        )
        .sort("rows", descending=True)
        .iter_rows(named=True)
    ):
        gain = 1 - r["model"] / r["table"]
        print(
            f"{r['history_level']:30} rows {r['rows']:6.1%}  table {r['table']:.4f}  "
            f"model {r['model']:.4f}  gain {gain:5.1%}  share of the lead {r['of_lead']:5.1%}"
        )
