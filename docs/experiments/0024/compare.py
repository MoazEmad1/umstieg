import argparse
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl
from polars.testing import assert_frame_equal

from umstieg.baselines import HORIZONS, history_tables, load, with_history
from umstieg.decision import subset_view
from umstieg.engine import model as engine_model
from umstieg.engine.counts import COLUMNS, history_for, write_counts
from umstieg.live import LIVE_COLUMNS, live_view
from umstieg.model import SOURCE_COLUMNS
from umstieg.repair import running_max

WARN = 0.75
SAME = 5e-7
TRIPS = ["service_date", "a_trip_id", "from_stop_id", "a_arr_plan", "b_trip_id", "to_stop_id"]


def expected(dataset: Path, model: Path, rows: list[int], counts: Path) -> pl.DataFrame:
    day = date.fromisoformat(dataset.stem)
    before = [day - timedelta(days=i) for i in range(7, 0, -1)]
    history = load(dataset.parent, before, COLUMNS)
    for d in before:
        write_counts(counts, d, history.filter(pl.col("day") == d))
    tables = history_for(counts, day, 7)
    evaluated = history_tables(history, day)
    for name in ("kind", "any", "slack"):
        assert_frame_equal(
            tables[name],
            evaluated[name],
            check_row_order=False,
            check_dtypes=False,
            check_exact=True,
        )
    assert tables["base_rate"] == evaluated["base_rate"]

    wanted = pl.DataFrame({"row": rows}, schema={"row": pl.Int64})
    live = [f"live_at_{h}" for h in HORIZONS]
    columns = list(dict.fromkeys([*SOURCE_COLUMNS, *LIVE_COLUMNS, "actual_gap", *live]))
    frame = (
        load(dataset.parent, [day], columns)
        .with_row_index("row")
        .with_columns(pl.col("row").cast(pl.Int64))
        .join(wanted, on="row", how="semi")
    )
    frame = subset_view(live_view(with_history(frame, tables)), "all")
    saved = engine_model.load(model)
    out = []
    for h in HORIZONS:
        ok = frame.filter(pl.col(f"live_ok_{h}"))
        p = running_max(saved["fitted"], ok, "free", h, saved["floor"][h])
        out.append(
            ok.select(
                "row",
                "held",
                minutes=pl.lit(h, pl.Int64),
                want_p=pl.Series(p),
                want_at=pl.col(f"live_at_{h}").dt.convert_time_zone("UTC"),
            )
        )
    return pl.concat(out)


def read(path: Path) -> pl.DataFrame:
    return pl.read_parquet(path).with_columns(
        pl.selectors.datetime(time_zone="*").dt.convert_time_zone("UTC")
    )


def share(condition: pl.Series) -> str:
    if not len(condition):
        return "none"
    return f"{condition.sum()} of {len(condition)}, {100 * condition.mean():.2f}%"


def scores(run: Path, want: pl.DataFrame) -> pl.DataFrame:
    added = read(run / "added.parquet").select("watch_id", "row", "kind", "a_arr_plan")
    got = read(run / "score.parquet").select(
        "watch_id",
        pl.col("minutes").cast(pl.Int64),
        got_p="p",
        got_at="fetched_at",
    )
    alerts = read(run / "alert.parquet").filter(pl.col("p").is_null())
    return (
        want.join(added.filter(pl.col("row").is_not_null()), on="row")
        .join(got, on=["watch_id", "minutes"], how="left")
        .with_columns(
            as_cancelled=pl.col("watch_id").is_in(alerts["watch_id"].to_list()),
            same_at=(pl.col("got_at") == pl.col("want_at")).fill_null(False),
            difference=(pl.col("got_p") - pl.col("want_p")).abs(),
        )
        .with_columns(same=pl.col("same_at") & (pl.col("difference") < SAME).fill_null(False))
        .sort("watch_id", "minutes")
    )


def report_scores(s: pl.DataFrame, args) -> None:
    late = s.filter(pl.col("kind") == "random", pl.col("a_arr_plan") >= args.compare_from)
    print("\nScores against the dataset, random riders")
    print(f"  arriving from {args.compare_from:%H:%M}: same {share(late['same'])}")
    print(f"  missing {share(late['got_p'].is_null())}, other snapshot {share(~late['same_at'])}")
    inside = pl.col("want_at").is_between(*args.interrupt, closed="left")
    print(f"  in the hours with interruptions: same {share(late.filter(inside)['same'])}")
    print(f"  in the other hours: same {share(late.filter(~inside)['same'])}")
    print(
        f"  missing, not alerted as cancelled: "
        f"{late.filter(pl.col('got_p').is_null(), ~pl.col('as_cancelled')).height}"
    )
    night = s.filter((pl.col("want_at") < args.history_at).all().over("watch_id"))
    scored = night.filter(pl.col("got_p").is_not_null())
    if scored.height:
        flips = (scored["got_p"] < WARN) != (scored["want_p"] < WARN)
        print(f"Before the history of the day before, {night['watch_id'].n_unique()} riders")
        print(f"  different probability {share(scored['difference'] >= SAME)}")
        print(
            f"  median difference {100 * scored['difference'].median():.2f} points,"
            f" 95% under {100 * scored['difference'].quantile(0.95):.2f},"
            f" largest {100 * scored['difference'].max():.2f}"
        )
        print(f"  other side of {WARN} {share(flips)}")


def report_outcomes(run: Path, s: pl.DataFrame) -> pl.DataFrame:
    outcome = read(run / "outcome.parquet").select("watch_id", logged="held")
    riders = s.filter(pl.col("kind") == "random").unique("watch_id").select("watch_id", "held")
    both = riders.join(outcome, on="watch_id", how="left")
    same = (both["held"] == both["logged"]).fill_null(False)
    print("\nOutcomes against the dataset, random riders")
    print(f"  same {share(same)}, unknown {both['logged'].null_count()}")
    return outcome


def report_cancelled(run: Path) -> None:
    riders = read(run / "added.parquet").filter(pl.col("kind") == "cancelled")
    alerts = read(run / "alert.parquet").select(
        "watch_id", "rule", alert_at="fetched_at", alert_p="p"
    )
    joined = riders.join(alerts, on="watch_id", how="left").with_columns(
        in_time=(pl.col("alert_at") < pl.col("off_plan")).fill_null(False)
    )
    print("\nConnections with a cancelled trip")
    print(f"  alerted before its planned time {share(joined['in_time'])}")
    for side in ("a", "b"):
        print(f"  {side.upper()}: {share(joined.filter(pl.col('off_side') == side)['in_time'])}")
    by_model = joined.filter(pl.col("in_time") & pl.col("alert_p").is_not_null()).height
    print(f"  {by_model} of them by the model, the rest because of the cancellation")
    late = joined.filter(pl.col("alert_at") >= pl.col("off_plan")).height
    print(f"  {late} alerted after the planned time, {joined['alert_at'].null_count()} never")


def report_alerts(run: Path, s: pl.DataFrame) -> None:
    alerts = read(run / "alert.parquet")
    outbox = read(run / "outbox.parquet")
    random_riders = s.filter(pl.col("kind") == "random")["watch_id"].unique()
    print("\nAlerts")
    print(
        f"  {alerts.height} alerts, {outbox.height} in the outbox,"
        f" riders with more than one: {alerts.height - alerts['watch_id'].n_unique()}"
        f" and {outbox.height - outbox['watch_id'].n_unique()}"
    )
    ran = alerts.filter(pl.col("p").is_null(), pl.col("watch_id").is_in(random_riders.to_list()))
    print(f"  random riders alerted as cancelled although both trips ran: {ran.height}")
    watch = read(run / "watch.parquet")
    print(f"  connections never closed: {watch['done_at'].null_count()} of {watch.height}")


def report_snapshots(run: Path) -> pl.DataFrame:
    log = read(run / "snapshots.parquet")
    feed = log.filter(pl.col("trip_updates") > 0)
    print("\nSeconds from a new file to the end of the engine's work, polls with a feed")
    for mode in ("real", "step", "build", "kill", "down"):
        part = feed.filter(pl.col("mode") == mode)
        if part.height:
            print(
                f"  {mode:5} {part.height:5} snapshots: median {part['done_s'].median():.1f},"
                f" 95% under {part['done_s'].quantile(0.95):.1f}, max {part['done_s'].max():.1f};"
                f" written after {part['written_s'].median():.1f} (median)"
            )
    slowest = feed.filter(pl.col("mode").is_in(["real", "step"])).sort("done_s").tail(3)
    for r in slowest.iter_rows(named=True):
        print(
            f"  slow: {r['snapshot']} {r['mode']} written {r['written_s']:.1f}"
            f" done {r['done_s']:.1f}, {r['open_watches']} open"
        )
    print(f"  most connections open at once: {log['open_watches'].max()}")
    return log


def report_containers(run: Path) -> None:
    c = pl.read_csv(run / "containers.csv").with_columns(pl.col("memory") / 1e6)
    c = c.sort("container", "at").with_columns(
        cpu=pl.col("cpu_ns").diff().over("container").clip(0) / 1e9,
        gap=pl.col("at").diff().over("container"),
    )
    print("\nMemory in MB, without file cache")
    for phase in ("real", "step", "interrupt", "build"):
        part = c.filter(pl.col("phase") == phase)
        if part.is_empty():
            continue
        together = part.group_by("at").agg(pl.col("memory").sum())
        print(
            f"  {phase}: together at most {together['memory'].max():.0f},"
            f" median {together['memory'].median():.0f}"
        )
        for service, m, top in (
            part.group_by("service")
            .agg(pl.col("memory").median(), pl.col("memory").max().alias("top"))
            .sort("top", descending=True)
            .iter_rows()
        ):
            print(f"    {service:12} median {m:6.0f}  max {top:6.0f}")
    print("\nCPU seconds per minute")
    for phase in ("real", "build"):
        part = c.filter(pl.col("phase") == phase)
        if part.is_empty():
            continue
        minutes = (part["at"].max() - part["at"].min()) / 60
        by = part.group_by("service").agg(pl.col("cpu").sum() / minutes).sort("cpu")
        total = by["cpu"].sum()
        print(f"  {phase}: {total:.1f} together, over {minutes:.0f} minutes")
        for service, cpu in by.reverse().iter_rows():
            print(f"    {service:12} {cpu:5.1f}  {100 * cpu / total:3.0f}%")


def report_nightly(run: Path, live: Path, dataset: Path) -> None:
    nightly = json.loads((run / "nightly.json").read_text())
    print(
        f"\nNightly build: {nightly and round(nightly['seconds'] / 60, 1)} minutes,"
        f" exit {nightly and nightly['exit']}"
    )
    built = live / dataset.name
    if not built.exists():
        print("  no dataset")
        return
    columns = [*TRIPS, "held"]
    ours = pl.read_parquet(built, columns=columns)
    theirs = pl.read_parquet(dataset, columns=columns)
    both = ours.join(theirs, on=TRIPS, how="inner", nulls_equal=True)
    print(
        f"  {ours.height} rows against {theirs.height},"
        f" {100 * (ours.height / theirs.height - 1):+.3f}%; {both.height} in both"
    )
    print(f"  same outcome {share(both['held'] == both['held_right'])}")


def moment(text: str) -> datetime:
    return datetime.fromisoformat(text)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--live", type=Path, required=True)
    parser.add_argument("--compare-from", type=moment, required=True)
    parser.add_argument("--history-at", type=moment, required=True)
    parser.add_argument("--interrupt", type=moment, nargs=2, required=True)
    parser.add_argument("--tables", type=Path)
    args = parser.parse_args()

    added = read(args.run / "added.parquet")
    rows = added["row"].drop_nulls().to_list()
    print("Riders:", dict(added["kind"].value_counts().sort("kind").iter_rows()))
    s = scores(args.run, expected(args.dataset, args.model, rows, args.run / "expected"))
    report_scores(s, args)
    report_outcomes(args.run, s)
    report_cancelled(args.run)
    report_alerts(args.run, s)
    log = report_snapshots(args.run)
    report_containers(args.run)
    events = json.loads((args.run / "events.json").read_text())
    print(f"\nInterruptions: {len(events)}")
    for service in dict.fromkeys(e["service"] for e in events):
        for kind in ("kill", "down"):
            back = [e["back_s"] for e in events if (e["service"], e["kind"]) == (service, kind)]
            if back:
                print(
                    f"  {service:9} {kind}: {len(back)} times, caught up after"
                    f" {np.median(back):.0f} s, at most {max(back):.0f}"
                )
    report_nightly(args.run, args.live, args.dataset)
    print("\nRun:", json.loads((args.run / "run.json").read_text()))
    if args.tables:
        s.write_csv(args.tables / "scores.csv", float_precision=6)
        log.write_csv(args.tables / "snapshots.csv", float_precision=2)


if __name__ == "__main__":
    main()
