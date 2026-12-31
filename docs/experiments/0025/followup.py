import ast
from datetime import timedelta
from pathlib import Path

import polars as pl
from compare import SAME, moment, read, share
from report import report_scores

data = Path("../data/0025")
runs = {"27 Dec": data / "stopped-27-dec", "31 Dec": data / "stopped-31-dec", "full": data / "run"}
first = Path("../data/0024/run")
dataset = Path("../data/datasets/final/2026-12-15.parquet")


def containers(run: Path) -> pl.DataFrame:
    return (
        pl.read_csv(run / "containers.csv")
        .sort("container", "at")
        .with_columns(
            pl.col("memory") / 1e6,
            cpu=pl.col("cpu_ns").diff().over("container").clip(0) / 1e9,
        )
    )


def highest(c: pl.DataFrame) -> float:
    return c.group_by("at").agg(pl.col("memory").sum())["memory"].max()


def attempts() -> None:
    print("The three attempts")
    for name, run in runs.items():
        log = (data / "run.log" if name == "full" else run / "run.log").read_text()
        line = next(x for x in log.splitlines() if x.startswith("nightly build: "))
        c = containers(run)
        real = c.filter(pl.col("phase") == "real")
        minutes = (real["at"].max() - real["at"].min()) / 60
        laptop = pl.read_csv(run / "laptop.csv").filter(pl.col("phase") == "real")
        busy = laptop.filter(pl.col("top_cores") > 1)
        print(
            f"  {name}: nightly job {ast.literal_eval(line.split(': ', 1)[1])['seconds']:.0f} s,"
            f" memory {highest(c.filter(pl.col('phase') == 'build')):.0f} MB with it,"
            f" {highest(real):.0f} at real speed; {minutes:.0f} minutes at real speed,"
            f" {real['cpu'].sum() / minutes:.1f} CPU s a minute,"
            f" another program over one core for {busy['seconds'].sum():.0f} s"
        )


def scores(run: Path) -> pl.DataFrame:
    name = run / "score.csv"
    s = pl.read_csv(name) if name.exists() else pl.read_parquet(run / "score.parquet")
    return s.select(
        pl.col("watch_id", "minutes").cast(pl.Int64), "snapshot_id", pl.col("p").cast(pl.Float64)
    )


def same_scores() -> None:
    print("\nScores of the stopped attempts against the full run")
    full = scores(runs["full"])
    for name in ("27 Dec", "31 Dec"):
        both = scores(runs[name]).join(full, on=["watch_id", "minutes"], how="left", suffix="_full")
        same = (pl.col("snapshot_id") == pl.col("snapshot_id_full")) & (
            (pl.col("p") - pl.col("p_full")).abs() < SAME
        )
        print(f"  {name}: same {share(both.select(same.fill_null(False))['snapshot_id'])}")


def memory() -> None:
    c = containers(runs["full"])
    build = c.filter(pl.col("phase") == "build")["at"].min()
    print("\nMemory")
    print(f"  recorded for {(build - c['at'].min()) / 60:.0f} minutes before the nightly job")
    print(f"  highest moment of the run {highest(c):.0f} MB")
    top = c.group_by("service").agg(pl.col("memory").max()).sort("memory", descending=True)
    parts = ", ".join(f"{s} {m:.0f}" for s, m in top.iter_rows())
    print(f"  every service at its own highest: {top['memory'].sum():.0f} MB ({parts})")


def same_riders() -> None:
    print("\nThe same riders in 0024")
    added = read(runs["full"] / "added.parquet").select("rider", "row", "kind", "watch_id")
    before = read(first / "added.parquet").with_row_index("rider")
    before = before.select(pl.col("rider").cast(pl.Int64), before="watch_id")
    held = pl.read_parquet(dataset, columns=["held"]).with_row_index("row")
    held = held.with_columns(pl.col("row").cast(pl.Int64))
    now = read(runs["full"] / "outcome.parquet").select("watch_id", now="held")
    then = read(first / "outcome.parquet").select(before="watch_id", then="held")
    closed = (
        read(runs["full"] / "watch.parquet")
        .filter(pl.col("done_at").is_not_null())
        .select("watch_id")
        .join(added.filter(pl.col("row").is_not_null()), on="watch_id")
        .join(before, on="rider")
        .join(held, on="row")
        .join(now, on="watch_id", how="left")
        .join(then, on="before", how="left")
    )
    for column, name in (("now", "now"), ("then", "0024")):
        same = (closed["held"] == closed[column]).fill_null(False)
        print(f"  outcome as in the dataset, {name}: {share(same)}")

    end = read(runs["full"] / "snapshots.parquet")["fetched_at"].max()
    keys = ["rider", "fetched_at", "rule"]
    alerts = read(runs["full"] / "alert.parquet").join(added, on="watch_id").select(keys)
    earlier = (
        read(first / "alert.parquet")
        .rename({"watch_id": "before"})
        .join(before, on="before")
        .join(added.select("rider"), on="rider", how="semi")
        .filter(pl.col("fetched_at") < end + timedelta(seconds=1))
        .select(keys)
    )
    both = alerts.join(earlier, on=keys, how="semi").height
    print(f"  alerts {alerts.height}, in 0024 {earlier.height}, the same {both}")
    for r in alerts.join(earlier, on=keys, how="anti").iter_rows():
        print(f"    only now: rider {r[0]} at {r[1]:%H:%M}, {r[2]}")
    for r in earlier.join(alerts, on=keys, how="anti").iter_rows():
        print(f"    only in 0024: rider {r[0]} at {r[1]:%H:%M}, {r[2]}")


attempts()
same_scores()
memory()
same_riders()
for start, end in (("01:30", "04:30"), ("07:00", "08:15")):
    window = [moment(f"2026-12-15T{t}+00:00") for t in (start, end)]
    report_scores(runs["full"], first, *window)
