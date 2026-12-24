from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from umstieg import feedtable
from umstieg.baselines import CONNECTION, day_type, days_between, load
from umstieg.engine import model
from umstieg.live import live_view
from umstieg.repair import running_max
from umstieg.walk import day_frame

data = Path("../data/datasets/final")
training = Path("../data/datasets/transfers")
change = date(2026, 12, 13)
weekdays = [d for d in days_between(date(2026, 12, 8), date(2026, 12, 21)) if d.weekday() < 5]
saved = model.load(Path("../data/engine"))
tables = feedtable.fit(training, days_between(date(2026, 11, 18), date(2026, 11, 24)), ("listed",))


def plan_moved(day: date) -> pl.DataFrame:
    rows = load(data, days_between(day - timedelta(days=7), day), [*CONNECTION, "slack"])
    past = rows.filter((pl.col("day") < day) & (pl.col("day_type") == day_type(day)))
    now = rows.filter(pl.col("day") == day).group_by(CONNECTION)
    then = past.group_by(CONNECTION).agg(then=pl.col("slack").mean())
    return (
        now.agg(now=pl.col("slack").mean())
        .join(then, on=CONNECTION, nulls_equal=True)
        .select(*CONNECTION, moved=(pl.col("now") - pl.col("then")).abs() >= 60)
    )


def group() -> pl.Expr:
    kept = pl.col("history_level") == "connection, same kind of day"
    return (
        pl.when(kept & pl.col("moved"))
        .then(pl.lit("history, planned gap moved"))
        .when(kept)
        .then(pl.lit("history, same planned gap"))
        .otherwise(pl.lit("no history for this kind of day"))
    )


def left_over(rows: pl.DataFrame, columns: list[str]) -> float:
    x = np.column_stack([np.ones(rows.height), *(rows[c].to_numpy() for c in columns)])
    y = rows["held"].cast(pl.Float64).to_numpy()
    return float(((y - x @ np.linalg.lstsq(x, y)[0]) ** 2).sum())


parts = []
for day in weekdays:
    frame = day_frame(data, day, 7).filter(pl.col("live_ok_5")).sample(400_000, seed=1)
    frame = frame.join(
        plan_moved(day), on=CONNECTION, how="left", nulls_equal=True, maintain_order="left"
    )
    view = feedtable.view_at(live_view(frame), "all", "listed")
    held = pl.col("held").cast(pl.Float64)
    q = feedtable.predict(tables, view, "listed", 5)
    p = running_max(saved["fitted"], view, "free", 5, saved["floor"][5])
    parts.append(
        view.select(
            "held", "history", group=group(), day=pl.lit(day), table_p=pl.Series(q)
        ).with_columns(
            table=(pl.col("table_p") - held) ** 2,
            model=(pl.Series(p) - held) ** 2,
        )
    )
scored = pl.concat(parts).with_columns(after=pl.col("day") > change)

print(f"400,000 random rows of each weekday at 5 minutes, model {saved['facts']['commit'][:7]}")
print("\nLead over the feed table per day")
for r in (
    scored.group_by("day")
    .agg(lead=1 - pl.col("model").sum() / pl.col("table").sum())
    .sort("day")
    .iter_rows(named=True)
):
    print(f"{r['day']:%a %d %b}  {r['lead']:.1%}")

totals = scored.group_by("after").agg(total=pl.len(), all_table=pl.col("table").sum())
print("\nBy history, before and after 13 December")
for r in (
    scored.group_by("group", "after")
    .agg(rows=pl.len(), table=pl.col("table").sum(), model=pl.col("model").sum())
    .join(totals, on="after")
    .sort("group", "after")
    .iter_rows(named=True)
):
    print(
        f"{r['group']:32} {'after ' if r['after'] else 'before'}  "
        f"rows {r['rows'] / r['total']:6.1%}  table {r['table'] / r['rows']:.4f}  "
        f"model {r['model'] / r['rows']:.4f}  lead {1 - r['model'] / r['table']:5.1%}  "
        f"points of the total lead {100 * (r['table'] - r['model']) / r['all_table']:.2f}"
    )

print("\nWithout the model: what history adds to the table, rows with the same planned gap")
kept = scored.filter(pl.col("group") == "history, same planned gap")
for day in weekdays:
    rows = kept.filter(pl.col("day") == day)
    added = left_over(rows, ["table_p"]) - left_over(rows, ["table_p", "history"])
    lead = rows["table"].sum() - rows["model"].sum()
    print(
        f"{day:%a %d %b}  history adds {added / rows['table'].sum():.1%}  "
        f"model lead {lead / rows['table'].sum():.1%}"
    )
