import argparse
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from umstieg.baselines import HORIZONS, days_between, table
from umstieg.live import all_live, live_view
from umstieg.model import fit, sample_fraction, split_day
from umstieg.modes import is_rail
from umstieg.repair import floors, running_max
from umstieg.sharpness import parse_range
from umstieg.uncertainty import draws, interval
from umstieg.walk import EXTRA, at_walk, day_frame, drawn, walk_expr

COSTS = (1, 3, 9)
MARGINS = tuple(range(-120, 601, 15))
BINS = 10_000
SUBSETS = ("all", "rail")
FIRST = tuple(sorted(HORIZONS, reverse=True))
AHEAD = 600
TABLES = ("p", "d", "low", "ever", "misses", "back")
COUNTS = ("rows", "warned", "missed", "caught", "false_alarm", "false_comfort")


def cut_off(k: int) -> float:
    return k / (k + 1)


def subset_view(frame: pl.DataFrame, subset: str) -> pl.DataFrame:
    if subset == "rail":
        return at_walk(frame.filter(is_rail()), walk_expr(180))
    return at_walk(frame, walk_expr("listed"))


def slack(h: int) -> pl.Expr:
    return pl.col(f"forecast_gap_{h}") - pl.col("min_transfer_time")


def slack_counts(view: pl.DataFrame, d: pl.Expr) -> pl.DataFrame:
    return (
        view.group_by(d=d.clip(MARGINS[0] - 1, MARGINS[-1]))
        .agg(rows=pl.len(), missed=(~pl.col("held")).sum())
        .with_columns(pl.col("rows", "missed").cast(pl.Int64))
    )


def summed(parts: list[pl.DataFrame], key: str) -> pl.DataFrame:
    return pl.concat(parts).group_by(key).agg(pl.col("rows", "missed").sum()).sort(key)


def cost(k: int, missed_unwarned, held_warned):
    return k * missed_unwarned + held_warned


def best_margin(counts: pl.DataFrame, k: int) -> int:
    d = counts["d"].to_numpy()
    rows = counts["rows"].to_numpy()
    missed = counts["missed"].to_numpy()
    costs = []
    for m in MARGINS:
        warned = d < m
        costs.append(cost(k, missed[~warned].sum(), (rows - missed)[warned].sum()))
    return MARGINS[int(np.argmin(costs))]


def training(data_dir: Path, days: list[date], history_days: int, rows: int, seed: int):
    fraction = sample_fraction(data_dir, days, rows)
    samples, counts = [], {(s, h): [] for s in SUBSETS for h in HORIZONS}
    for i, d in enumerate(days):
        frame = day_frame(data_dir, d, history_days)
        samples.append(split_day(frame, fraction, seed + i)[0])
        for h in HORIZONS:
            live = live_view(frame.filter(pl.col(f"live_ok_{h}")))
            for s in SUBSETS:
                counts[(s, h)].append(slack_counts(subset_view(live, s), slack(h)))
        del frame
    walk = drawn(live_view(all_live(pl.concat(samples, how="vertical_relaxed"))), seed)
    fitted = fit(walk, seed, kinds=("free",), extra=EXTRA)
    margins = {
        (s, k, h): best_margin(summed(counts[(s, h)], "d"), k)
        for s in SUBSETS
        for k in COSTS
        for h in HORIZONS
    }
    return fitted, floors(walk), margins, walk.height


def bins(p: np.ndarray) -> np.ndarray:
    return np.minimum((p * BINS).astype(np.int64), BINS - 1)


def score_day(fitted, floor, margins, frame: pl.DataFrame, day: date) -> dict:
    frame = frame.with_row_index("row")
    out = {key: [] for key in TABLES}
    for s in SUBSETS:
        moments = []
        for h in HORIZONS:
            view = subset_view(live_view(frame.filter(pl.col(f"live_ok_{h}"))), s)
            if view.is_empty():
                continue
            p = running_max(fitted, view, "free", h, floor[h])
            scored = view.select(
                "row",
                "held",
                d=slack(h),
                lead=pl.col(f"live_lead_{h}"),
                every=pl.all_horizontal(pl.col(f"live_ok_{x}") for x in HORIZONS),
            ).with_columns(p=pl.Series(p), bin=pl.Series(bins(p)))
            stamp = {"subset": pl.lit(s), "minutes": pl.lit(h), "day": pl.lit(day)}
            out["p"].append(
                scored.group_by("bin")
                .agg(rows=pl.len(), missed=(~pl.col("held")).sum())
                .with_columns(**stamp)
            )
            out["d"].append(slack_counts(scored, pl.col("d")).with_columns(**stamp))
            moments.append(
                scored.filter("every").select(
                    "row",
                    "held",
                    pl.col("p").alias(f"p_{h}"),
                    pl.col("d").alias(f"d_{h}"),
                    pl.col("lead").alias(f"lead_{h}"),
                )
            )
        if len(moments) < len(HORIZONS):
            continue
        rows = moments[0]
        for m in moments[1:]:
            rows = rows.join(m.drop("held"), on="row")
        stamp = {"subset": pl.lit(s), "day": pl.lit(day)}
        out["low"].append(
            rows.group_by(bin=pl.Series(bins(np.min([rows[f"p_{h}"] for h in HORIZONS], axis=0))))
            .agg(rows=pl.len(), missed=(~pl.col("held")).sum())
            .with_columns(**stamp)
        )
        out["ever"].append(
            pl.DataFrame(
                {
                    "rows": [rows.height],
                    "feed_ever": [
                        int(
                            rows.select(pl.any_horizontal(pl.col(f"d_{h}") < 0 for h in HORIZONS))
                            .to_series()
                            .sum()
                        )
                    ],
                }
            ).with_columns(**stamp)
        )
        out["misses"].append(rows.filter(~pl.col("held")).drop("row", "held").with_columns(**stamp))
        out["back"].append(taken_back(rows, margins, s).with_columns(**stamp))
    return out


def warnings(rows: pl.DataFrame, margins: dict, subset: str) -> dict[str, dict[int, np.ndarray]]:
    k = 3
    return {
        "feed": {h: (rows[f"d_{h}"] < 0).to_numpy() for h in HORIZONS},
        f"buffered k={k}": {
            h: (rows[f"d_{h}"] < margins[(subset, k, h)]).to_numpy() for h in HORIZONS
        },
        f"model k={k}": {h: (rows[f"p_{h}"] < cut_off(k)).to_numpy() for h in HORIZONS},
    }


def taken_back(rows: pl.DataFrame, margins: dict, subset: str) -> pl.DataFrame:
    out = []
    for method, warned in warnings(rows, margins, subset).items():
        for before, after in zip(FIRST[:-1], FIRST[1:], strict=True):
            out.append(
                {
                    "method": method,
                    "step": f"{before} to {after}",
                    "warned": int(warned[before].sum()),
                    "taken_back": int((warned[before] & ~warned[after]).sum()),
                }
            )
    return pl.DataFrame(out)


def counts_below(hist: pl.DataFrame, column: str, limit) -> dict[str, int]:
    rows = int(hist["rows"].sum())
    missed = int(hist["missed"].sum())
    below = hist.filter(pl.col(column) < limit)
    warned = int(below["rows"].sum())
    caught = int(below["missed"].sum())
    return {
        "rows": rows,
        "warned": warned,
        "missed": missed,
        "caught": caught,
        "false_alarm": warned - caught,
        "false_comfort": missed - caught,
    }


def matched_bin(hist: pl.DataFrame, share: float) -> int:
    per_bin = hist.group_by("bin").agg(pl.col("rows").sum()).sort("bin")
    full = np.zeros(BINS + 1)
    full[per_bin["bin"].to_numpy() + 1] = per_bin["rows"].to_numpy()
    below = np.cumsum(full) / full.sum()
    return int(np.argmin(np.abs(below - share)))


def decision_table(hists: dict, margins: dict) -> tuple[pl.DataFrame, dict]:
    p_hist, d_hist = hists["p"], hists["d"]
    rows, matched = [], {}
    for s in SUBSETS:
        for h in HORIZONS:
            ph = p_hist.filter((pl.col("subset") == s) & (pl.col("minutes") == h))
            dh = d_hist.filter((pl.col("subset") == s) & (pl.col("minutes") == h))
            if ph.is_empty():
                continue
            feed_share = dh.filter(pl.col("d") < 0)["rows"].sum() / dh["rows"].sum()
            matched[(s, h)] = matched_bin(ph, feed_share)
            for day in sorted(ph["day"].unique()):
                pd_ = ph.filter(pl.col("day") == day)
                dd = dh.filter(pl.col("day") == day)
                methods = {"feed": counts_below(dd, "d", 0)}
                for k in COSTS:
                    methods[f"buffered k={k}"] = counts_below(dd, "d", margins[(s, k, h)])
                    methods[f"model k={k}"] = counts_below(pd_, "bin", round(cut_off(k) * BINS))
                methods["model matched"] = counts_below(pd_, "bin", matched[(s, h)])
                for method, c in methods.items():
                    rows.append({"subset": s, "minutes": h, "day": day, "method": method, **c})
    return pl.DataFrame(rows), matched


def first_warning(misses: pl.DataFrame, warned: dict[int, np.ndarray]) -> np.ndarray:
    seconds = np.zeros(misses.height)
    open_ = np.ones(misses.height, dtype=bool)
    for h in FIRST:
        now = open_ & warned[h]
        seconds[now] = misses[f"lead_{h}"].to_numpy()[now]
        open_ &= ~now
    return seconds


def warning_table(hists: dict) -> tuple[pl.DataFrame, dict]:
    low, misses = hists["low"], hists["misses"]
    rows, matched = [], {}
    for s in SUBSETS:
        lh = low.filter(pl.col("subset") == s)
        ms = misses.filter(pl.col("subset") == s)
        if lh.is_empty():
            continue
        all_rows = hists["ever"].filter(pl.col("subset") == s)
        share = all_rows["feed_ever"].sum() / all_rows["rows"].sum()
        matched[s] = matched_bin(lh, share)
        cut = matched[s] / BINS
        methods = {
            "feed": {h: (ms[f"d_{h}"] < 0).to_numpy() for h in HORIZONS},
            "model matched": {h: (ms[f"p_{h}"] < cut).to_numpy() for h in HORIZONS},
        }
        days = ms["day"].to_numpy()
        for method, warned in methods.items():
            seconds = first_warning(ms, warned)
            for day in sorted(lh["day"].unique()):
                today = days == day
                day_rows = all_rows.filter(pl.col("day") == day)
                if method == "feed":
                    ever = int(day_rows["feed_ever"].sum())
                else:
                    low_today = lh.filter((pl.col("day") == day) & (pl.col("bin") < matched[s]))
                    ever = int(low_today["rows"].sum())
                rows.append(
                    {
                        "subset": s,
                        "day": day,
                        "method": method,
                        "rows": int(day_rows["rows"].sum()),
                        "ever_warned": ever,
                        "misses": int(today.sum()),
                        "warning_seconds": float(seconds[today].sum()),
                        "ahead": int((seconds[today] >= AHEAD).sum()),
                    }
                )
    return pl.DataFrame(rows), matched


def per_day(table_: pl.DataFrame, keys: dict, column: str, days: list) -> np.ndarray:
    picked = table_
    for k, v in keys.items():
        picked = picked.filter(pl.col(k) == v)
    sums = dict(picked.group_by("day").agg(pl.col(column).sum()).iter_rows())
    return np.array([sums.get(d, 0) for d in days], dtype=float)


def ratio_diff(a: np.ndarray, b: np.ndarray, den: np.ndarray, idx: np.ndarray) -> np.ndarray:
    return (a[idx].sum(axis=-1) - b[idx].sum(axis=-1)) / den[idx].sum(axis=-1)


def bootstrap(a, b, den, boot) -> dict:
    whole = np.arange(len(den))[None, :]
    low, high = interval(ratio_diff(a, b, den, boot))
    return {
        "difference": float(ratio_diff(a, b, den, whole)[0]),
        "low": low,
        "high": high,
        "days_first_lower": int((a < b).sum()),
    }


def method_costs(days_table: pl.DataFrame, keys: dict, k: int, days: list) -> np.ndarray:
    fc = per_day(days_table, keys, "false_comfort", days)
    fa = per_day(days_table, keys, "false_alarm", days)
    return 1000 * cost(k, fc, fa)


def report(
    tables: dict, margins: dict, matched: dict, matched_ever: dict, count: int, seed: int
) -> str:
    days_table, warn_table, back_table = tables["decision"], tables["warning"], tables["back"]
    days = sorted(days_table["day"].unique())
    boot = draws(1, len(days), count, seed)[1]
    parts = []

    rows = [
        {"subset": s, "k": k, **{f"margin_{h}": margins[(s, k, h)] for h in HORIZONS}}
        for s in SUBSETS
        for k in COSTS
    ]
    parts += ["Buffer for the feed in seconds, chosen on the training days", table(rows), ""]

    for s in SUBSETS:
        totals = (
            days_table.filter(pl.col("subset") == s)
            .group_by("minutes", "method")
            .agg(pl.col(*COUNTS).sum())
            .with_columns(
                warned_share=pl.col("warned") / pl.col("rows"),
                caught_share=pl.col("caught") / pl.col("missed"),
                false_comfort_share=pl.col("false_comfort") / (pl.col("rows") - pl.col("warned")),
                false_alarms_per_1000=1000 * pl.col("false_alarm") / pl.col("rows"),
                false_comforts_per_1000=1000 * pl.col("false_comfort") / pl.col("rows"),
            )
            .sort("minutes", "method")
            .drop(*COUNTS[1:])
        )
        with pl.Config(tbl_width_chars=250, tbl_rows=-1, float_precision=4, fmt_str_lengths=30):
            parts += [f"Warnings on {s} rows", str(totals), ""]

    for s in SUBSETS:
        rows = []
        for k in COSTS:
            for h in HORIZONS:
                base = {"subset": s, "minutes": h}
                den = per_day(days_table, {**base, "method": "feed"}, "rows", days)
                if not den.sum():
                    continue
                raw = method_costs(days_table, {**base, "method": "feed"}, k, days)
                buf = method_costs(days_table, {**base, "method": f"buffered k={k}"}, k, days)
                mod = method_costs(days_table, {**base, "method": f"model k={k}"}, k, days)
                vs_buf = bootstrap(mod, buf, den, boot)
                vs_raw = bootstrap(mod, raw, den, boot)
                rows.append(
                    {
                        "k": k,
                        "minutes": h,
                        "feed": f"{raw.sum() / den.sum():.2f}",
                        "buffered": f"{buf.sum() / den.sum():.2f}",
                        "model": f"{mod.sum() / den.sum():.2f}",
                        "gain_vs_buffered": f"{(buf.sum() - mod.sum()) / buf.sum():.4f}",
                        "gain_vs_feed": f"{(raw.sum() - mod.sum()) / raw.sum():.4f}",
                        "buffered_low": f"{vs_buf['low']:.3f}",
                        "buffered_high": f"{vs_buf['high']:.3f}",
                        "buffered_days_model_lower": vs_buf["days_first_lower"],
                        "feed_low": f"{vs_raw['low']:.3f}",
                        "feed_high": f"{vs_raw['high']:.3f}",
                        "feed_days_model_lower": vs_raw["days_first_lower"],
                    }
                )
        with pl.Config(tbl_width_chars=250, tbl_rows=-1):
            parts += [
                f"Cost per 1000 connections on {s} rows (k per missed connection without a "
                "warning, 1 per needless warning); low and high bound model minus the other, "
                f"from {count} draws of days",
                table(rows),
                "",
            ]

    for s in SUBSETS:
        rows = []
        for h in HORIZONS:
            base = {"subset": s, "minutes": h}
            den = per_day(days_table, {**base, "method": "feed"}, "missed", days)
            if not den.sum():
                continue
            feed = per_day(days_table, {**base, "method": "feed"}, "caught", days)
            mod = per_day(days_table, {**base, "method": "model matched"}, "caught", days)
            d = bootstrap(mod, feed, den, boot)
            warned = (
                days_table.filter((pl.col("subset") == s) & (pl.col("minutes") == h))
                .group_by("method")
                .agg(pl.col("warned", "rows").sum())
            )
            share = dict(warned.select("method", pl.col("warned") / pl.col("rows")).iter_rows())
            rows.append(
                {
                    "minutes": h,
                    "cut_off": matched[(s, h)] / BINS,
                    "feed_warned": f"{share['feed']:.4f}",
                    "model_warned": f"{share['model matched']:.4f}",
                    "feed_caught": f"{feed.sum() / den.sum():.4f}",
                    "model_caught": f"{mod.sum() / den.sum():.4f}",
                    "difference": f"{d['difference']:.4f}",
                    "low": f"{d['low']:.4f}",
                    "high": f"{d['high']:.4f}",
                }
            )
        parts += [f"Same share warned as the feed, {s} rows: misses caught", table(rows), ""]

    rows = []
    for s in SUBSETS:
        keys = {"subset": s}
        den = per_day(warn_table, {**keys, "method": "feed"}, "misses", days)
        if not den.sum():
            continue
        feed = per_day(warn_table, {**keys, "method": "feed"}, "warning_seconds", days)
        mod = per_day(warn_table, {**keys, "method": "model matched"}, "warning_seconds", days)
        d = bootstrap(mod, feed, den, boot)
        total = per_day(warn_table, {**keys, "method": "feed"}, "rows", days).sum()
        for method in ("feed", "model matched"):
            mk = {**keys, "method": method}
            ever = per_day(warn_table, mk, "ever_warned", days).sum()
            seconds = per_day(warn_table, mk, "warning_seconds", days).sum()
            ahead = per_day(warn_table, mk, "ahead", days).sum()
            rows.append(
                {
                    "subset": s,
                    "method": method,
                    "cut_off": "" if method == "feed" else f"{matched_ever[s] / BINS:.4f}",
                    "ever_warned": f"{ever / total:.4f}",
                    "minutes_per_miss": f"{seconds / den.sum() / 60:.2f}",
                    "ahead_10_min": f"{ahead / den.sum():.4f}",
                    "low": "",
                    "high": "",
                    "days_model_more": "",
                }
            )
        rows.append(
            {
                "subset": s,
                "method": "model minus feed",
                "cut_off": "",
                "ever_warned": "",
                "minutes_per_miss": f"{d['difference'] / 60:.2f}",
                "ahead_10_min": "",
                "low": f"{d['low'] / 60:.2f}",
                "high": f"{d['high'] / 60:.2f}",
                "days_model_more": str(int((mod > feed).sum())),
            }
        )
    with pl.Config(tbl_width_chars=250, tbl_rows=-1, fmt_str_lengths=40):
        parts += [
            "Minutes of warning per missed connection, rows with all three moments; "
            "model at the feed's share of rows warned at some moment",
            table(rows),
            "",
        ]

    back = (
        back_table.group_by("subset", "method", "step")
        .agg(pl.col("warned", "taken_back").sum())
        .with_columns(share=pl.col("taken_back") / pl.col("warned"))
        .sort("subset", "method", "step")
    )
    with pl.Config(tbl_width_chars=250, tbl_rows=-1, float_precision=4, fmt_str_lengths=30):
        parts += ["Warnings taken back at the next moment", str(back)]
    return "\n".join(parts) + "\n"


def long_table(tables: dict[str, pl.DataFrame]) -> pl.DataFrame:
    keys = ["table", "subset", "minutes", "step", "method", "day"]
    parts = []
    for name, frame in tables.items():
        framed = frame.with_columns(table=pl.lit(name))
        for key in keys:
            if key not in framed.columns:
                framed = framed.with_columns(pl.lit(None, dtype=pl.String).alias(key))
        values = [c for c in framed.columns if c not in keys]
        parts.append(
            framed.with_columns(
                pl.col("minutes").cast(pl.String), pl.col(values).cast(pl.Float64)
            ).unpivot(index=keys, on=values, variable_name="measure")
        )
    return pl.concat(parts).sort(keys + ["measure"])


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Score warnings from the model and the feed.")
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

    collected = {key: [] for key in TABLES}
    for d in test_days:
        out = score_day(fitted, floor, margins, day_frame(args.data, d, args.history_days), d)
        for key, value in out.items():
            collected[key] += value
    hists = {key: pl.concat(value, how="vertical_relaxed") for key, value in collected.items()}
    days_table, matched = decision_table(hists, margins)
    warn_table, matched_ever = warning_table(hists)
    tables = {"decision": days_table, "warning": warn_table, "back": hists["back"]}

    args.days_table.parent.mkdir(parents=True, exist_ok=True)
    long_table(tables).write_csv(args.days_table)
    print(report(tables, margins, matched, matched_ever, args.draws, args.seed), end="")


if __name__ == "__main__":
    main()
