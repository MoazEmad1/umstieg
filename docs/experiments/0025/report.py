import argparse
import json
from datetime import datetime
from pathlib import Path

import compare as first
import polars as pl
from compare import SAME, read, share

from umstieg.engine.counts import CONNECTION

PLAN = ["kind", "a_route_id", "from_stop_id", "a_arr_plan", "b_route_id", "to_stop_id"]
HISTORY = {"history", "history_n", "history_level"}


def scored(run: Path, riders: pl.DataFrame) -> pl.DataFrame:
    scores = read(run / "score.parquet").select(
        "watch_id", "minutes", "p", "inputs", at="fetched_at"
    )
    return riders.select("rider", "watch_id", *PLAN).join(scores, on="watch_id")


def reason(row: dict) -> str:
    if row["p"] is None or row["p_first"] is None:
        return "only in 0024" if row["p"] is None else "only in this run"
    now, then = json.loads(row["inputs"]), json.loads(row["inputs_first"])
    changed = {k for k in now if now[k] != then.get(k)}
    if row["at"] != row["at_first"]:
        return "other snapshot"
    if changed <= HISTORY:
        return "history" if changed else "same inputs"
    return "inputs: " + ", ".join(sorted(changed))


def report_scores(run: Path, earlier: Path, start: datetime, end: datetime) -> None:
    riders = read(run / "added.parquet").with_columns(pl.col("rider").cast(pl.Int64))
    before = read(earlier / "added.parquet").with_row_index("rider")
    before = before.with_columns(pl.col("rider").cast(pl.Int64))
    before = before.join(riders, on="rider", how="semi")
    left = riders.sort("rider").select("rider", *PLAN)
    assert left.equals(before.sort("rider").select("rider", *PLAN))

    keys = ["rider", "minutes"]
    both = scored(run, riders).join(
        scored(earlier, before), on=keys, how="full", coalesce=True, suffix="_first"
    )
    inside = [pl.col(c).is_between(start, end).fill_null(False) for c in ("at", "at_first")]
    both = both.filter(inside[0] | inside[1])
    same = (
        (pl.col("at") == pl.col("at_first")) & ((pl.col("p") - pl.col("p_first")).abs() < SAME)
    ).fill_null(False)
    print(f"\nScores against 0024, from {start:%H:%M} to {end:%H:%M}")
    print(f"  same {share(both.select(same=same)['same'])}")
    different = both.filter(~same)
    reasons = pl.Series("reason", [reason(r) for r in different.iter_rows(named=True)], pl.String)
    for text, n in reasons.value_counts().sort("count", descending=True).iter_rows():
        print(f"  {n}: {text}")
    for r in different.sort(keys).head(20).iter_rows(named=True):
        print(
            f"    rider {r['rider']} at {r['minutes']}: {r['p_first']} at {r['at_first']},"
            f" now {r['p']} at {r['at']}"
        )


def report_outcomes(run: Path, dataset: Path) -> None:
    stops = ["a_route_id", "from_stop_id", "b_route_id", "to_stop_id"]
    held = pl.read_parquet(dataset, columns=["held", *stops]).with_row_index("row")
    held = held.with_columns(pl.col("row").cast(pl.Int64))
    watch = read(run / "watch.parquet").select("watch_id", "done_at")
    outcome = read(run / "outcome.parquet").select("watch_id", logged="held")
    riders = (
        read(run / "added.parquet")
        .filter(pl.col("row").is_not_null())
        .join(watch, on="watch_id")
        .join(held, on="row", suffix="_dataset")
        .join(outcome, on="watch_id", how="left")
    )
    assert riders.select(stops).equals(
        riders.select(pl.col(f"{c}_dataset").alias(c) for c in stops)
    )
    closed = riders.filter(pl.col("done_at").is_not_null())
    same = (closed["held"] == closed["logged"]).fill_null(False)
    print("\nOutcomes against the dataset")
    print(f"  closed {closed.height} of {riders.height}")
    print(f"  same {share(same)}, unknown {closed['logged'].null_count()}")
    for r in closed.filter(~same).iter_rows(named=True):
        print(f"    rider {r['rider']}: dataset {r['held']}, engine {r['logged']}")
    alerts = read(run / "alert.parquet")
    print(f"  alerts {alerts.height}, riders with one {alerts['watch_id'].n_unique()}")


def report_nightly(run: Path, live: Path, dataset: Path) -> None:
    nightly = json.loads((run / "nightly.json").read_text())
    print(f"\nNightly job for {dataset.stem}: {nightly['seconds']:.0f} s, exit {nightly['exit']}")
    ours = pl.read_parquet(live / "counts" / f"{dataset.stem}.connection.parquet")
    rows = pl.read_parquet(dataset, columns=[*CONNECTION, "held"])
    theirs = rows.group_by(CONNECTION).agg(
        pl.len().cast(pl.Int64).alias("n"), pl.col("held").sum().cast(pl.Int64)
    )
    n, wanted = ours["n"].sum(), rows.height
    print(f"  {n} connections against {wanted}, {100 * (n / wanted - 1):+.4f}%")
    both = ours.join(theirs, on=CONNECTION, how="full", nulls_equal=True, suffix="_dataset")
    both = both.with_columns(pl.col("n", "held", "n_dataset", "held_dataset").fill_null(0))
    other = both.filter(
        (pl.col("n") != pl.col("n_dataset")) | (pl.col("held") != pl.col("held_dataset"))
    )
    print(f"  lines with another count: {other.height} of {both.height}")


def report_laptop(run: Path) -> None:
    c = pl.read_csv(run / "laptop.csv").filter(pl.col("phase") == "real")
    busy = c.filter(pl.col("top_cores") > 1)
    print("\nOther programs on the laptop in the hour at real speed")
    print(f"  together {c['cores'].mean():.2f} cores on average, at most {c['cores'].max():.2f}")
    print(f"  one program over one core for {busy['seconds'].sum() / 60:.1f} minutes")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("--earlier", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--night-dataset", type=Path, required=True)
    parser.add_argument("--live", type=Path, required=True)
    parser.add_argument("--window", type=first.moment, nargs=2, required=True)
    parser.add_argument("--tables", type=Path)
    args = parser.parse_args()

    kinds = read(args.run / "added.parquet")["kind"].value_counts().sort("kind")
    print("Riders:", dict(kinds.iter_rows()))
    log = first.report_snapshots(args.run)
    first.report_containers(args.run)
    report_nightly(args.run, args.live, args.night_dataset)
    report_scores(args.run, args.earlier, *args.window)
    report_outcomes(args.run, args.dataset)
    report_laptop(args.run)
    print("\nRun:", json.loads((args.run / "run.json").read_text()))
    if args.tables:
        log.write_csv(args.tables / "snapshots.csv", float_precision=2)


if __name__ == "__main__":
    main()
