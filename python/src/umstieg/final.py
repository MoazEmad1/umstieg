import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from umstieg import decision, feedtable, hold
from umstieg.baselines import HORIZONS, day_type, days_between, table
from umstieg.live import live_view
from umstieg.modes import is_rail
from umstieg.repair import running_max
from umstieg.sharpness import parse_range
from umstieg.uncertainty import aggregate, brier_diff, draws, interval
from umstieg.walk import at_walk, day_frame, walk_expr

CHANGE = date(2026, 12, 13)
VIEWS = (("all", "listed"), ("all", "120"), ("all", "180"), ("all", "300"), ("rail", "180"))
MIN_GROUP_ROWS = 10_000
MIN_REFERENCE_ROWS = 1_000
LEVELS = ("connection, same kind of day", "connection, any day", "modes and slack", "base rate")


def view_at(frame: pl.DataFrame, subset: str, walk: str) -> pl.DataFrame:
    if subset == "rail":
        frame = frame.filter(is_rail())
    return at_walk(frame, walk_expr(walk if walk == "listed" else int(walk)))


def brier_day(fitted: dict, floor: dict, frame: pl.DataFrame, day: date) -> list[pl.DataFrame]:
    parts = []
    for h in HORIZONS:
        base = live_view(frame.filter(pl.col(f"live_ok_{h}")))
        for subset, walk in VIEWS:
            view = view_at(base, subset, walk)
            if view.is_empty():
                continue
            held = view["held"].to_numpy()
            scores = {
                "feed": view[f"feed_{h}"].to_numpy(),
                "model": running_max(fitted, view, "free", h, floor[h]),
            }
            for name, p in scores.items():
                parts.append(
                    aggregate(held, p).with_columns(
                        model=pl.lit(name),
                        subset=pl.lit(subset),
                        walk=pl.lit(walk),
                        day=pl.lit(day),
                        minutes=pl.lit(h, dtype=pl.Int32),
                    )
                )
    return parts


def checks_day(frame: pl.DataFrame, day: date, manifest: dict) -> dict:
    levels = dict(frame.group_by("history_level").len().iter_rows())
    stats = manifest.get("stats", {})
    no_mode = frame.filter(pl.col("a_mode").is_null() | pl.col("b_mode").is_null()).height
    return {
        "day": day,
        "rows": frame.height,
        "no_mode": no_mode,
        **{level: levels.get(level, 0) for level in LEVELS},
        "arrivals": stats.get("arrivals", 0),
        "arrivals_without_connection": stats.get("arrivals_without_connection", 0),
    }


def hours_day(frame: pl.DataFrame, day: date) -> pl.DataFrame:
    return frame.group_by("hour").agg(rows=pl.len()).with_columns(day=pl.lit(day))


def reference_hours(data_dir: Path, days: list[date]) -> pl.DataFrame:
    parts = [
        pl.read_parquet(data_dir / f"{d.isoformat()}.parquet", columns=["hour"])
        .group_by("hour")
        .agg(rows=pl.len())
        .with_columns(weekday=pl.lit(d.weekday()))
        for d in days
    ]
    return (
        pl.concat(parts)
        .group_by("weekday", "hour")
        .agg(reference=pl.col("rows").mean())
        .sort("weekday", "hour")
    )


def gap_table(hours: pl.DataFrame, reference: pl.DataFrame) -> pl.DataFrame:
    weekday = pl.col("day").map_elements(lambda d: d.weekday(), return_dtype=pl.Int64)
    return (
        pl.DataFrame({"day": hours["day"].unique()})
        .with_columns(weekday=weekday)
        .join(reference, on="weekday")
        .join(hours, on=["day", "hour"], how="left")
        .with_columns(pl.col("rows").fill_null(0))
        .group_by("day")
        .agg(
            rows=pl.col("rows").sum(),
            reference=pl.col("reference").sum(),
            hours_below_half=(
                (pl.col("reference") >= MIN_REFERENCE_ROWS)
                & (pl.col("rows") < pl.col("reference") / 2)
            ).sum(),
        )
        .with_columns(ratio=pl.col("rows") / pl.col("reference"))
        .sort("day")
    )


def keyed(days_table: pl.DataFrame) -> pl.DataFrame:
    return days_table.with_columns(
        model=pl.concat_str("model", pl.lit(" "), "subset", pl.lit(" "), "walk"), seed=pl.lit(0)
    )


def brier_of(days_table: pl.DataFrame, keys: dict, days=None) -> float:
    picked = days_table
    for k, v in keys.items():
        picked = picked.filter(pl.col(k) == v)
    if days is not None:
        picked = picked.filter(pl.col("day").is_in(days))
    rows = picked["rows"].sum()
    return picked["sse"].sum() / rows if rows else float("nan")


def reliability(days_table: pl.DataFrame, keys: dict, days=None) -> pl.DataFrame:
    picked = days_table
    for k, v in keys.items():
        picked = picked.filter(pl.col(k) == v)
    if days is not None:
        picked = picked.filter(pl.col("day").is_in(days))
    return (
        picked.group_by("tenth")
        .agg(pl.col("rows", "sum_p", "held").sum())
        .with_columns(
            predicted=pl.col("sum_p") / pl.col("rows"),
            share_held=pl.col("held") / pl.col("rows"),
        )
        .with_columns(gap=100 * (pl.col("share_held") - pl.col("predicted")))
        .select((pl.col("tenth") / 10).alias("group"), "rows", "predicted", "share_held", "gap")
        .sort("group")
    )


def largest_gap(rel: pl.DataFrame) -> tuple[float, float]:
    big = rel.filter(pl.col("rows") >= MIN_GROUP_ROWS)
    if big.is_empty():
        return float("nan"), float("nan")
    worst = big.row(int(big["gap"].abs().arg_max()), named=True)
    return worst["gap"], worst["group"]


def model_keys(subset: str, walk: str, h: int, model: str = "model") -> dict:
    return {"model": model, "subset": subset, "walk": walk, "minutes": h}


def report_brier(days_table: pl.DataFrame, count: int, seed: int) -> list[str]:
    test_table = keyed(days_table)
    days = sorted(days_table["day"].unique())
    s, d = draws(1, len(days), count, seed)
    whole = (np.array([0]), np.arange(len(days))[None, :])
    rows = []
    for subset, walk in VIEWS:
        for h in HORIZONS:
            feed = brier_of(days_table, model_keys(subset, walk, h, "feed"))
            mod = brier_of(days_table, model_keys(subset, walk, h))
            if np.isnan(feed):
                continue
            first = (f"feed {subset} {walk}", h)
            second = (f"model {subset} {walk}", h)
            low, high = interval(brier_diff(test_table, first, second, s, d))
            per_day = [
                brier_diff(test_table, first, second, np.array([0]), np.array([[i]]))[0]
                for i in range(len(days))
            ]
            rows.append(
                {
                    "subset": subset,
                    "rider_walk": walk,
                    "minutes": h,
                    "feed": f"{feed:.6f}",
                    "model": f"{mod:.6f}",
                    "gain": f"{(feed - mod) / feed:.4f}",
                    "feed_minus_model": f"{brier_diff(test_table, first, second, *whole)[0]:.6f}",
                    "low": f"{low:.6f}",
                    "high": f"{high:.6f}",
                    "days_model_lower": int(sum(x > 0 for x in per_day)),
                }
            )
    with pl.Config(tbl_rows=-1):
        return [
            f"Brier score at the live moment; interval on feed minus model from {count} draws "
            "of days",
            table(rows),
            "",
        ]


def report_calibration(days_table: pl.DataFrame) -> list[str]:
    days = sorted(days_table["day"].unique())
    kinds = {k: [d for d in days if day_type(d) == k] for k in ("weekday", "saturday", "sunday")}
    kinds["weekend"] = kinds["saturday"] + kinds["sunday"]
    rows = []
    for subset, walk in (("all", "listed"), ("rail", "180")):
        for label, picked in (("all days", None), *kinds.items()):
            if picked is not None and not picked:
                continue
            row = {"subset": subset, "rider_walk": walk, "days": label}
            for h in HORIZONS:
                gap, group = largest_gap(
                    reliability(days_table, model_keys(subset, walk, h), picked)
                )
                row[f"largest_gap_{h}"] = f"{gap:.2f}"
                row[f"group_{h}"] = group
            rows.append(row)
    parts = [
        f"Largest reliability gap in points (share held minus predicted), groups with at least "
        f"{MIN_GROUP_ROWS} rows",
        table(rows),
        "",
    ]
    for subset, walk in (("all", "listed"), ("rail", "180")):
        for label, picked in (("all days", None), ("weekend", kinds["weekend"])):
            if picked is not None and not picked:
                continue
            rel = reliability(days_table, model_keys(subset, walk, 5), picked)
            with pl.Config(tbl_rows=-1, float_precision=4):
                parts += [
                    f"Reliability, {subset} rows at walk {walk}, 5 minutes, {label}",
                    str(rel),
                ]
                parts.append("")
    return parts


def report_days(days_table: pl.DataFrame, change: date) -> list[str]:
    days = sorted(days_table["day"].unique())
    rows = []
    for d in days:
        feed = brier_of(days_table, model_keys("all", "listed", 5, "feed"), [d])
        tab = brier_of(days_table, model_keys("all", "listed", 5, feedtable.NAME), [d])
        mod = brier_of(days_table, model_keys("all", "listed", 5), [d])
        rows.append(
            {
                "day": d,
                "day_type": day_type(d),
                "timetable": "new" if d >= change else "old",
                "feed": f"{feed:.6f}",
                "feed_table": f"{tab:.6f}",
                "model": f"{mod:.6f}",
                "gain": f"{(feed - mod) / feed:.4f}",
                "gain_vs_table": f"{(tab - mod) / tab:.4f}",
            }
        )
    parts = ["Per day, all rows at the listed walk time, 5 minutes", table(rows), ""]

    weekdays = [d for d in days if day_type(d) == "weekday"]
    split = []
    for label, picked in (
        ("before", [d for d in weekdays if d < change]),
        ("after", [d for d in weekdays if d >= change]),
    ):
        if not picked:
            continue
        feed = brier_of(days_table, model_keys("all", "listed", 5, "feed"), picked)
        tab = brier_of(days_table, model_keys("all", "listed", 5, feedtable.NAME), picked)
        mod = brier_of(days_table, model_keys("all", "listed", 5), picked)
        split.append(
            {
                "weekdays": label,
                "days": len(picked),
                "feed": f"{feed:.6f}",
                "feed_table": f"{tab:.6f}",
                "model": f"{mod:.6f}",
                "gain": (feed - mod) / feed,
                "gain_vs_table": (tab - mod) / tab,
            }
        )
    if len(split) == 2:
        diff = 100 * (split[1]["gain"] - split[0]["gain"])
        parts.append(
            f"Timetable change on {change}: weekday gain after minus before, {diff:.2f} points"
        )
        lead = 100 * (split[1]["gain_vs_table"] - split[0]["gain_vs_table"])
        parts.append(f"The same for the gain over the feed table, {lead:.2f} points")
    for row in split:
        for column in ("gain", "gain_vs_table"):
            row[column] = f"{row[column]:.4f}"
    parts += ["Weekdays before and after the timetable change, 5 minutes", table(split), ""]
    return parts


def report_checks(checks: pl.DataFrame, gaps: pl.DataFrame) -> list[str]:
    shares = checks.with_columns(
        *[(pl.col(level) / pl.col("rows")).alias(level) for level in LEVELS],
        no_mode=pl.col("no_mode") / pl.col("rows"),
        no_connection=pl.col("arrivals_without_connection") / pl.col("arrivals"),
    ).drop("arrivals", "arrivals_without_connection")
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=300, float_precision=4):
        return [
            "Per day: share of rows at each history level, rows without a mode, and arrivals "
            "with no connection",
            str(shares.drop("rows")),
            "",
            f"Rows per day against the same weekday in the reference weeks; hours below half "
            f"of the reference, counting hours with at least {MIN_REFERENCE_ROWS} reference rows",
            str(gaps),
            "",
        ]


def days_csv(
    days_table, decision_tables, table_decisions, hold_table, checks, gaps
) -> pl.DataFrame:
    parts = [
        days_table.with_columns(pl.col("minutes").cast(pl.String), table=pl.lit("brier")),
        decision.long_table(decision_tables),
        table_decisions.with_columns(
            pl.col("minutes").cast(pl.String), table=pl.lit("feed table decision")
        ),
        hold_table.with_columns(table=pl.lit("hold")),
        checks.with_columns(table=pl.lit("checks")),
        gaps.with_columns(table=pl.lit("gaps")),
    ]
    return pl.concat(
        [p.with_columns(pl.col("day").cast(pl.String)) for p in parts], how="diagonal_relaxed"
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Score the model once on the locked weeks.")
    parser.add_argument("train_first", type=date.fromisoformat)
    parser.add_argument("train_last", type=date.fromisoformat)
    parser.add_argument("test", nargs="+", help="day ranges, e.g. 2026-12-08..2026-12-21")
    parser.add_argument("--history-days", type=int, default=7)
    parser.add_argument("--train-rows", type=int, default=4_000_000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--draws", type=int, default=10_000)
    parser.add_argument("--change", type=date.fromisoformat, default=CHANGE)
    parser.add_argument("--reference", required=True, help="day range for the rows per hour")
    parser.add_argument("--data", type=Path, default=Path("../data/datasets/transfers"))
    parser.add_argument("--test-data", type=Path, required=True)
    parser.add_argument("--days-table", type=Path, required=True)
    args = parser.parse_args(argv)

    train_days = days_between(args.train_first, args.train_last)
    test_days = [d for text in args.test for d in parse_range(text)]
    fitted, floor, margins, n = decision.training(
        args.data, train_days, args.history_days, args.train_rows, args.seed
    )
    rounds = ", ".join(str(fitted["models"][("free", h)].n_iter_) for h in HORIZONS)
    print(f"Training days {train_days[0]} to {train_days[-1]}")
    print(
        f"walk model: {n} rows, rounds {rounds}, floors "
        + ", ".join(f"{floor[h]:.0f}" for h in HORIZONS)
        + " s"
    )
    print("Test days " + ", ".join(d.isoformat() for d in test_days))
    print()

    tables = feedtable.fit(args.data, train_days)

    briers, checks, hours, holds = [], [], [], []
    table_decisions, table_holds = [], []
    collected = {key: [] for key in decision.TABLES}
    for d in test_days:
        frame = day_frame(args.test_data, d, args.history_days)
        manifest_path = args.test_data / f"{d.isoformat()}.json"
        manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
        briers += brier_day(fitted, floor, frame, d)
        checks.append(checks_day(frame, d, manifest))
        hours.append(hours_day(frame, d))
        for key, value in decision.score_day(fitted, floor, margins, frame, d).items():
            collected[key] += value
        holds += hold.score_day(fitted, floor, margins, frame, d)
        briers += feedtable.brier_day(tables, frame, d)
        table_decisions += feedtable.decision_day(tables, frame, d)
        table_holds += feedtable.hold_day(tables, frame, d)
        del frame

    days_table = pl.concat([b.select(feedtable.BRIER_COLUMNS) for b in briers]).sort(
        "model", "subset", "walk", "day", "minutes", "tenth"
    )
    hists = {key: pl.concat(value, how="vertical_relaxed") for key, value in collected.items()}
    decision_days, matched = decision.decision_table(hists, margins)
    warn_table, matched_ever = decision.warning_table(hists)
    decision_tables = {"decision": decision_days, "warning": warn_table, "back": hists["back"]}
    hold_table = pl.DataFrame(holds)
    all_holds = pl.concat([hold_table, pl.DataFrame(table_holds)])
    table_days = pl.DataFrame(table_decisions)
    all_decisions = pl.concat([decision_days, table_days], how="diagonal_relaxed")
    check_table = pl.DataFrame(checks)
    gaps = gap_table(pl.concat(hours), reference_hours(args.data, parse_range(args.reference)))

    args.days_table.parent.mkdir(parents=True, exist_ok=True)
    days_csv(days_table, decision_tables, table_days, all_holds, check_table, gaps).write_csv(
        args.days_table
    )

    parts = report_brier(days_table, args.draws, args.seed)
    parts += report_calibration(days_table)
    parts += report_days(days_table, args.change)
    parts += report_checks(check_table, gaps)
    print("\n".join(parts))
    print(decision.report(decision_tables, margins, matched, matched_ever, args.draws, args.seed))
    print(hold.report(hold_table, margins, args.draws, args.seed, fixed=hold.CHOSEN))
    print(feedtable.report(days_table, all_decisions, all_holds, args.draws, args.seed), end="")


if __name__ == "__main__":
    main()
