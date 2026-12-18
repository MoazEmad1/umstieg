import argparse
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from umstieg.baselines import HORIZONS, days_between, table
from umstieg.decision import SUBSETS, cost, cut_off, slack, subset_view, training
from umstieg.live import all_live, live_view
from umstieg.repair import running_max
from umstieg.sharpness import parse_range
from umstieg.uncertainty import draws, interval
from umstieg.walk import day_frame

K = 3
SURE = 1
RULES = ("last only", "first", "two in a row", "two in a row, early if sure")
METHODS = ("model", "buffered")
MEASURES = (
    "rows",
    "missed",
    "alerts",
    "needless",
    "missed_unalerted",
    "warning_seconds",
    "disagreed",
    "at_20",
    "at_10",
    "at_5",
)
SLACK = 0.05
CHOSEN = "two in a row, early if sure"


def moments(fitted, floor, frame: pl.DataFrame, subset: str) -> pl.DataFrame:
    view = subset_view(live_view(all_live(frame)), subset)
    if view.is_empty():
        return pl.DataFrame()
    return view.select(
        "held",
        *[slack(h).alias(f"d_{h}") for h in HORIZONS],
        *[pl.col(f"live_lead_{h}").alias(f"lead_{h}") for h in HORIZONS],
    ).with_columns(
        pl.Series(f"p_{h}", running_max(fitted, view, "free", h, floor[h])) for h in HORIZONS
    )


def warned(rows: pl.DataFrame, method: str, margins: dict, subset: str) -> dict:
    if method == "model":
        out = {h: (rows[f"p_{h}"] < cut_off(K)).to_numpy() for h in HORIZONS}
        out["sure"] = (rows["p_20"] < cut_off(SURE)).to_numpy()
    else:
        out = {h: (rows[f"d_{h}"] < margins[(subset, K, h)]).to_numpy() for h in HORIZONS}
        out["sure"] = (rows["d_20"] < margins[(subset, SURE, 20)]).to_numpy()
    return out


def alert_moment(w: dict, rule: str) -> np.ndarray:
    at = np.where(w[5], 5, 0)
    if rule == "last only":
        return at
    if rule == "first":
        return np.where(w[20], 20, np.where(w[10], 10, at))
    at = np.where(w[20] & w[10], 10, at)
    if rule == "two in a row":
        return at
    if rule == "two in a row, early if sure":
        return np.where(w["sure"], 20, at)
    raise ValueError(rule)


def disagreed(w: dict, at: np.ndarray) -> np.ndarray:
    out = np.zeros(at.shape, dtype=bool)
    for h in HORIZONS:
        later = [x for x in HORIZONS if x < h]
        if later:
            out |= (at == h) & ~np.logical_and.reduce([w[x] for x in later])
    return out


def counts(rows: pl.DataFrame, w: dict, rule: str) -> dict:
    at = alert_moment(w, rule)
    held = rows["held"].to_numpy()
    alerted = at > 0
    lead = np.zeros(rows.height)
    for h in HORIZONS:
        lead[at == h] = rows[f"lead_{h}"].to_numpy()[at == h]
    return {
        "rows": rows.height,
        "missed": int((~held).sum()),
        "alerts": int(alerted.sum()),
        "needless": int((alerted & held).sum()),
        "missed_unalerted": int((~alerted & ~held).sum()),
        "warning_seconds": float(lead[alerted & ~held].sum()),
        "disagreed": int(disagreed(w, at).sum()),
        **{f"at_{h}": int((at == h).sum()) for h in HORIZONS},
    }


def score_day(fitted, floor, margins, frame: pl.DataFrame, day: date) -> list[dict]:
    out = []
    for s in SUBSETS:
        rows = moments(fitted, floor, frame, s)
        if rows.is_empty():
            continue
        for method in METHODS:
            w = warned(rows, method, margins, s)
            for rule in RULES:
                out.append(
                    {"subset": s, "method": method, "rule": rule, "day": day}
                    | counts(rows, w, rule)
                )
    return out


def per_day(days_table: pl.DataFrame, keys: dict, column: str, days: list) -> np.ndarray:
    picked = days_table
    for k, v in keys.items():
        picked = picked.filter(pl.col(k) == v)
    values = dict(picked.select("day", column).iter_rows())
    return np.array([values.get(d, 0) for d in days], dtype=float)


def day_costs(days_table, keys, days) -> np.ndarray:
    missed = per_day(days_table, keys, "missed_unalerted", days)
    needless = per_day(days_table, keys, "needless", days)
    return 1000 * cost(K, missed, needless)


def compare(a: np.ndarray, b: np.ndarray, den: np.ndarray, boot: np.ndarray, scale=1.0) -> dict:
    whole = (a.sum() - b.sum()) / den.sum()
    low, high = interval((a[boot].sum(axis=-1) - b[boot].sum(axis=-1)) / den[boot].sum(axis=-1))
    return {
        "difference": f"{whole / scale:.2f}",
        "relative": f"{(a.sum() - b.sum()) / b.sum():.4f}" if b.sum() else "",
        "low": f"{low / scale:.2f}",
        "high": f"{high / scale:.2f}",
        "days_first_lower": int((a / np.maximum(den, 1) < b / np.maximum(den, 1)).sum()),
    }


def summary(days_table: pl.DataFrame, subset: str) -> pl.DataFrame:
    return (
        days_table.filter(pl.col("subset") == subset)
        .group_by("method", "rule")
        .agg(pl.col(*MEASURES).sum())
        .with_columns(
            alerts_per_1000=1000 * pl.col("alerts") / pl.col("rows"),
            needless_per_1000=1000 * pl.col("needless") / pl.col("rows"),
            missed_unalerted_per_1000=1000 * pl.col("missed_unalerted") / pl.col("rows"),
            cost_per_1000=1000
            * (K * pl.col("missed_unalerted") + pl.col("needless"))
            / pl.col("rows"),
            minutes_per_miss=pl.col("warning_seconds") / pl.col("missed") / 60,
            disagreed_share=pl.col("disagreed") / pl.col("alerts"),
            **{f"share_at_{h}": pl.col(f"at_{h}") / pl.col("alerts") for h in HORIZONS},
        )
        .sort("method", pl.col("rule").replace_strict(RULES, range(len(RULES))))
    )


def chosen(totals: pl.DataFrame) -> str:
    model = totals.filter(pl.col("method") == "model")
    cheapest = model["cost_per_1000"].min()
    within = model.filter(pl.col("cost_per_1000") <= (1 + SLACK) * cheapest)
    return within.sort("minutes_per_miss", descending=True)["rule"][0]


def report(days_table: pl.DataFrame, margins: dict, count: int, seed: int, fixed=None) -> str:
    days = sorted(days_table["day"].unique())
    boot = draws(1, len(days), count, seed)[1]
    parts = [
        "Feed buffers in seconds, chosen on the training days "
        f"(warn at cost {K}, sure at cost {SURE})",
        table(
            [
                {"subset": s, "k": k, **{f"margin_{h}": margins[(s, k, h)] for h in HORIZONS}}
                for s in SUBSETS
                for k in (K, SURE)
            ]
        ),
        "",
    ]
    picked = {}
    for s in SUBSETS:
        totals = summary(days_table, s)
        if totals.is_empty():
            continue
        with pl.Config(
            tbl_cols=-1, tbl_width_chars=400, tbl_rows=-1, float_precision=4, fmt_str_lengths=30
        ):
            parts += [
                f"Rules on {s} rows with all three moments, per 1000 connections "
                f"(cost {K} per missed connection without an alert, 1 per needless alert)",
                str(totals.drop(*MEASURES[1:])),
                "",
            ]

        rows = []
        for method in METHODS:
            base = {"subset": s, "method": method}
            den = per_day(days_table, {**base, "rule": "last only"}, "rows", days)
            missed = per_day(days_table, {**base, "rule": "last only"}, "missed", days)
            last = {**base, "rule": "last only"}
            for rule in RULES[1:]:
                keys = {**base, "rule": rule}
                c = compare(
                    day_costs(days_table, keys, days), day_costs(days_table, last, days), den, boot
                )
                m = compare(
                    per_day(days_table, keys, "warning_seconds", days),
                    per_day(days_table, last, "warning_seconds", days),
                    missed,
                    boot,
                    60,
                )
                rows.append(
                    {
                        "method": method,
                        "rule": rule,
                        "cost_difference": c["difference"],
                        "cost_relative": c["relative"],
                        "cost_low": c["low"],
                        "cost_high": c["high"],
                        "minutes_difference": m["difference"],
                        "minutes_low": m["low"],
                        "minutes_high": m["high"],
                    }
                )
        with pl.Config(tbl_width_chars=300, tbl_rows=-1, fmt_str_lengths=30):
            parts += [
                f"Each rule minus last only, {s} rows; low and high from {count} draws of days",
                table(rows),
                "",
            ]

        rows = []
        for method in METHODS:
            base = {"subset": s, "method": method}
            missed = per_day(days_table, {**base, "rule": "two in a row"}, "missed", days)
            early = {**base, "rule": "two in a row, early if sure"}
            two = {**base, "rule": "two in a row"}
            den = per_day(days_table, two, "rows", days)
            c = compare(
                day_costs(days_table, early, days), day_costs(days_table, two, days), den, boot
            )
            m = compare(
                per_day(days_table, early, "warning_seconds", days),
                per_day(days_table, two, "warning_seconds", days),
                missed,
                boot,
                60,
            )
            rows.append(
                {
                    "method": method,
                    "cost_difference": c["difference"],
                    "cost_relative": c["relative"],
                    "cost_low": c["low"],
                    "cost_high": c["high"],
                    "minutes_difference": m["difference"],
                    "minutes_low": m["low"],
                    "minutes_high": m["high"],
                }
            )
        parts += [f"Early if sure minus two in a row, {s} rows", table(rows), ""]

        rows = []
        for rule in RULES:
            mk = {"subset": s, "method": "model", "rule": rule}
            bk = {"subset": s, "method": "buffered", "rule": rule}
            den = per_day(days_table, mk, "rows", days)
            c = compare(day_costs(days_table, mk, days), day_costs(days_table, bk, days), den, boot)
            rows.append(
                {
                    "rule": rule,
                    "model_minus_buffered": c["difference"],
                    "relative": c["relative"],
                    "low": c["low"],
                    "high": c["high"],
                    "days_model_lower": c["days_first_lower"],
                }
            )
        with pl.Config(tbl_width_chars=300, tbl_rows=-1, fmt_str_lengths=30):
            parts += [f"Cost per 1000, model minus buffered feed, {s} rows", table(rows), ""]

        picked[s] = chosen(totals)
    if fixed:
        parts.append(f"Rule fixed before this run: {fixed}")
        return "\n".join(parts) + "\n"
    parts.append(
        f"Chosen rule (most minutes within {SLACK:.0%} of the cheapest model rule, all rows): "
        f"{picked['all']}"
    )
    if "rail" in picked:
        parts.append(f"Same choice on rail rows, for information only: {picked['rail']}")
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Score rules for when an alert goes out.")
    parser.add_argument("train_first", type=date.fromisoformat)
    parser.add_argument("train_last", type=date.fromisoformat)
    parser.add_argument("test", nargs="+", help="day ranges, e.g. 2026-11-14..2026-11-17")
    parser.add_argument("--history-days", type=int, default=7)
    parser.add_argument("--train-rows", type=int, default=4_000_000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--draws", type=int, default=10_000)
    parser.add_argument("--data", type=Path, default=Path("../data/datasets/transfers"))
    parser.add_argument("--days-table", type=Path, required=True)
    args = parser.parse_args(argv)

    train_days = days_between(args.train_first, args.train_last)
    test_days = [d for text in args.test for d in parse_range(text)]
    fitted, floor, margins, n = training(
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

    rows = []
    for d in test_days:
        rows += score_day(fitted, floor, margins, day_frame(args.data, d, args.history_days), d)
    days_table = pl.DataFrame(rows)

    args.days_table.parent.mkdir(parents=True, exist_ok=True)
    days_table.write_csv(args.days_table)
    print(report(days_table, margins, args.draws, args.seed), end="")


if __name__ == "__main__":
    main()
