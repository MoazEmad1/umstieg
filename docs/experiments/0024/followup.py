from datetime import UTC, datetime
from pathlib import Path

import polars as pl

run = Path("../data/0024/run")
dataset = Path("../data/datasets/final/2026-12-15.parquet")
built = Path("../data/0024/live/2026-12-15.parquet")
other_build = (
    datetime(2026, 12, 26, 8, 49, 30, tzinfo=UTC),
    datetime(2026, 12, 26, 8, 53, 10, tzinfo=UTC),
)
minute = pl.duration(minutes=1)


def table(name: str) -> pl.DataFrame:
    return pl.read_parquet(run / f"{name}.parquet").with_columns(
        pl.selectors.datetime(time_zone="*").dt.convert_time_zone("UTC")
    )


scores = pl.read_csv("../docs/experiments/0024/scores.csv", try_parse_dates=True)
added = table("added")
alerts = table("alert")
outcome = table("outcome")
watch = table("watch")
copies = pl.read_csv(
    run / "copies.csv",
    schema_overrides={"delay": pl.Int64, "trip_id": pl.String},
    try_parse_dates=True,
    infer_schema_length=None,
).with_columns(pl.selectors.datetime().dt.convert_time_zone("UTC"), linked=pl.col("linked") == "t")


def differences() -> None:
    trips = (
        pl.scan_parquet(dataset)
        .select(a="a_trip_id", b="b_trip_id")
        .with_row_index("row")
        .with_columns(pl.col("row").cast(pl.Int64))
        .collect()
    )
    seen = (
        copies.group_by("watch_id", "side", "trip_id")
        .agg(pl.col("fetched_at").min())
        .join(added.select("watch_id", "row"), on="watch_id")
        .join(
            trips.unpivot(index="row", variable_name="side", value_name="wanted"),
            on=["row", "side"],
        )
        .group_by("watch_id", "side")
        .agg(
            right=pl.col("fetched_at").filter(pl.col("trip_id") == pl.col("wanted")).min(),
            other=pl.col("fetched_at").filter(pl.col("trip_id") != pl.col("wanted")).min(),
        )
        .pivot("side", index="watch_id", values=["right", "other"])
    )
    second = pl.any_horizontal(
        (pl.col(f"other_{s}") <= pl.col("want_at"))
        & (pl.col(f"right_{s}").is_null() | (pl.col(f"right_{s}") > pl.col("want_at")))
        for s in ("a", "b")
    )
    late = scores.filter(
        pl.col("kind") == "random",
        pl.col("a_arr_plan") >= datetime(2026, 12, 15, 4, 30, tzinfo=UTC),
    )
    late = late.join(added.select("watch_id", "add_at"), on="watch_id").join(
        seen, on="watch_id", how="left"
    )
    reason = (
        pl.when(pl.col("as_cancelled") & pl.col("got_p").is_null())
        .then(pl.lit("already alerted as cancelled"))
        .when(pl.col("want_at") < pl.col("add_at"))
        .then(pl.lit("moment before the rider was added"))
        .when(second)
        .then(pl.lit("only a second copy of the trip was in the feed"))
        .otherwise(pl.lit("unexplained"))
    )
    print("Random riders arriving from 04:30, scores that differ")
    other = late.filter(~pl.col("same")).with_columns(reason=reason)
    for r in (
        other.group_by("reason")
        .agg(
            pl.len(),
            riders=pl.col("watch_id").n_unique(),
            largest=100 * pl.col("difference").max(),
            crossed=((pl.col("got_p") < 0.75) != (pl.col("want_p") < 0.75)).sum(),
        )
        .sort("len", descending=True)
        .iter_rows(named=True)
    ):
        largest = "" if r["largest"] is None else f", largest {r['largest']:.2f} points"
        print(
            f"  {r['reason']}: {r['len']} scores, {r['riders']} riders{largest},"
            f" {r['crossed']} on the other side of 0.75"
        )


def busy_minutes() -> None:
    start, end = (t.timestamp() for t in other_build)
    c = (
        pl.read_csv(run / "containers.csv")
        .sort("container", "at")
        .with_columns(cpu=pl.col("cpu_ns").diff().over("container").clip(0) / 1e9)
        .filter(pl.col("phase") == "real")
    )
    inside = pl.col("at").is_between(start, end)
    whole = (c["at"].max() - c["at"].min()) / 60
    print("\nThe real-speed hour, with and without the minutes of the other build")
    for name, part, minutes in (
        ("with the build", c.filter(inside), (end - start) / 60),
        ("without", c.filter(~inside), whole - (end - start) / 60),
    ):
        by = part.group_by("service").agg(pl.col("cpu").sum() / minutes)
        by = by.sort("cpu", descending=True)
        shares = ", ".join(f"{s} {v:.1f}" for s, v in by.iter_rows())
        print(f"  {name}: {by['cpu'].sum():.1f} CPU seconds a minute ({shares})")
    log = table("snapshots").filter(pl.col("mode") == "real")
    touched = (pl.col("released") < end) & (pl.col("released") + pl.col("done_s") > start)
    for name, part in (("with the build", log.filter(touched)), ("without", log.filter(~touched))):
        print(
            f"  {name}: {part.height} snapshots, median {part['done_s'].median():.1f} s,"
            f" max {part['done_s'].max():.1f}"
        )


def held_after(minutes: int) -> pl.DataFrame:
    trips = watch.select("watch_id", "done_at").join(copies, on="watch_id")
    linked = pl.col("linked").any().over("watch_id", "side")
    closing = pl.col("done_at") + (minutes - 30) * minute
    last = (
        trips.filter(pl.col("linked") | ~linked, pl.col("fetched_at") <= closing)
        .sort("fetched_at")
        .group_by("watch_id", "side")
        .agg(pl.col("time").last(), pl.col("delay").last())
        .with_columns(time=pl.when(pl.col("delay").is_not_null()).then(pl.col("time")))
        .pivot("side", index="watch_id", values="time")
    )
    return last.select("watch_id", gap=(pl.col("b") - pl.col("a")).dt.total_seconds())


def outcomes() -> None:
    truth = (
        pl.scan_parquet(dataset)
        .select("held", "min_transfer_time")
        .with_row_index("row")
        .with_columns(pl.col("row").cast(pl.Int64))
        .collect()
    )
    riders = (
        added.filter(pl.col("kind") == "random")
        .select("watch_id", "row")
        .join(truth, on="row")
        .join(outcome.select("watch_id", logged="held"), on="watch_id")
        .join(watch.select("watch_id", "done_at"), on="watch_id")
    )
    other = riders.filter(~pl.col("held").eq_missing(pl.col("logged")))
    after = (
        copies.join(other.select("watch_id", "done_at"), on="watch_id")
        .filter(pl.col("fetched_at") > pl.col("done_at"))
        .group_by("watch_id")
        .agg(m=(pl.col("fetched_at").max() - pl.col("done_at").first()).dt.total_seconds() / 60)
    )
    print(f"\nOutcomes that differ: {other.height}, unknown {other['logged'].null_count()}")
    print(
        f"  the feed changed a time after the engine had closed the connection:"
        f" {after.height}, at most {after['m'].max():.0f} minutes after"
    )
    for minutes in (30, 45, 60, 90):
        x = riders.join(held_after(minutes), on="watch_id", how="left").with_columns(
            again=pl.col("gap") >= pl.col("min_transfer_time")
        )
        same = x["held"].eq_missing(x["again"]).sum()
        print(f"  closed {minutes} minutes after the end: {same} of {x.height} the same")


def cancellations() -> None:
    riders = added.filter(pl.col("kind") == "cancelled").select("watch_id", "off_side", "off_plan")
    state = (
        copies.filter(pl.col("linked"))
        .join(riders, left_on=["watch_id", "side"], right_on=["watch_id", "off_side"])
        .sort("fetched_at")
        .group_by("watch_id")
        .agg(
            pl.col("off_plan").first(),
            last=pl.col("stop_state").last(),
            skipped=pl.col("fetched_at").filter(pl.col("stop_state") == "SKIPPED").min(),
            whole=pl.col("trip_cancelled_at").first(),
        )
        .join(alerts.select("watch_id", at="fetched_at"), on="watch_id", how="left")
        .with_columns(
            in_time=(pl.col("at") < pl.col("off_plan")).fill_null(False),
            told=pl.min_horizontal("skipped", "whole"),
        )
    )
    ran = state.filter(pl.col("last") == "NO_DATA")
    real = state.filter(pl.col("last") != "NO_DATA")
    late = real.filter(~pl.col("in_time"))
    print(f"\nConnections with a cancelled trip: {state.height}")
    print(f"  marked NO_DATA, not cancelled: {ran.height}")
    print(f"  of the other {real.height}, alerted in time: {real['in_time'].sum()}")
    print(
        f"  of the {late.height} without an alert in time, first in the feed after the planned"
        f" time: {late.filter(pl.col('told') >= pl.col('off_plan')).height}"
    )
    lead = real.filter(pl.col("in_time")).select(
        m=(pl.col("off_plan") - pl.col("at")).dt.total_seconds() / 60
    )["m"]
    print(f"  minutes ahead: median {lead.median():.0f}, 90% at least {lead.quantile(0.1):.0f}")


def warnings() -> None:
    held = scores.unique("watch_id").select("watch_id", "held")
    r = held.join(alerts.select("watch_id", "p"), on="watch_id", how="left", coalesce=True).join(
        alerts.select("watch_id", alerted=pl.lit(True)), on="watch_id", how="left"
    )
    r = r.join(added.filter(pl.col("kind") == "random").select("watch_id"), on="watch_id")
    model = r.filter(pl.col("p").is_not_null())
    gone = r.filter(pl.col("alerted") & pl.col("p").is_null())
    print(f"\nRandom riders: {r.height}, missed {(~r['held']).sum()}")
    print(f"  alerted by the model {model.height}, missed {(~model['held']).sum()}")
    print(f"  alerted as cancelled {gone.height}, missed {(~gone['held']).sum()}")
    silent = r.filter(pl.col("alerted").is_null(), ~pl.col("held"))
    print(f"  missed without an alert {silent.height}")


def nightly() -> None:
    trips = ["service_date", "a_trip_id", "from_stop_id", "a_arr_plan", "b_trip_id", "to_stop_id"]
    lost = pl.read_parquet(dataset, columns=trips).join(
        pl.read_parquet(built, columns=trips), on=trips, how="anti", nulls_equal=True
    )
    print(f"\nRows missing in the nightly build: {lost.height}")
    print(f"  planned arrivals from {lost['a_arr_plan'].min()} to {lost['a_arr_plan'].max()}")


differences()
busy_minutes()
outcomes()
cancellations()
warnings()
nightly()
