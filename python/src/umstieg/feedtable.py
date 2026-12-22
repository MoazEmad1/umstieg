import argparse
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from umstieg import hold
from umstieg.baselines import HORIZONS, days_between, table
from umstieg.decision import (
    COSTS,
    SUBSETS,
    bootstrap,
    cost,
    cut_off,
    slack,
    subset_view,
)
from umstieg.live import LIVE_COLUMNS, all_live, live_view
from umstieg.modes import is_rail
from umstieg.sharpness import parse_range
from umstieg.uncertainty import aggregate, draws
from umstieg.walk import at_walk, walk_expr

NAME = "feed table"
STEP = 30
LIMIT = 900
MIN_ROWS = 200
CELL = ("spare", "a_mode", "b_mode", "a_live", "b_live")
WALKS = ("listed", "120", "180", "300")
VIEWS = (*(("all", w) for w in WALKS), ("rail", "180"))
COLUMNS = ["a_mode", "b_mode", "min_transfer_time", "slack", "held", "actual_gap", *LIVE_COLUMNS]
WALK_OF = {"all": "listed", "rail": "180"}
KEYS = ("measure", "what", "minutes")
BRIER_COLUMNS = (
    "model",
    "subset",
    "walk",
    "day",
    "minutes",
    "tenth",
    "rows",
    "sum_p",
    "held",
    "sse",
)


def read_day(data_dir: Path, day: date) -> pl.DataFrame:
    return pl.read_parquet(data_dir / f"{day.isoformat()}.parquet", columns=COLUMNS)


def walk_of(name: str) -> pl.Expr:
    return walk_expr(name if name == "listed" else int(name))


def view_at(live: pl.DataFrame, subset: str, walk: str) -> pl.DataFrame:
    return at_walk(live.filter(is_rail()) if subset == "rail" else live, walk_of(walk))


def cells(view: pl.DataFrame, h: int) -> pl.DataFrame:
    return view.select(
        "held",
        spare=(slack(h).clip(-LIMIT, LIMIT) / STEP).floor().cast(pl.Int32),
        a_mode=pl.col("a_mode").fill_null("none"),
        b_mode=pl.col("b_mode").fill_null("none"),
        a_live=pl.col(f"a_from_feed_{h}"),
        b_live=pl.col(f"b_from_feed_{h}"),
    )


def fit(data_dir: Path, days: list[date], walks=WALKS) -> dict:
    counted = {(w, h): [] for w in walks for h in HORIZONS}
    for d in days:
        frame = read_day(data_dir, d)
        for h in HORIZONS:
            live = live_view(frame.filter(pl.col(f"live_ok_{h}")))
            for w in walks:
                counted[(w, h)].append(
                    cells(at_walk(live, walk_of(w)), h)
                    .group_by(CELL)
                    .agg(rows=pl.len(), held=pl.col("held").sum())
                )
    out = {}
    for key, parts in counted.items():
        total = pl.concat(parts)
        fine = total.group_by(CELL).agg(pl.col("rows", "held").sum())
        coarse = total.group_by("spare").agg(pl.col("rows", "held").sum())
        share = pl.col("held") / pl.col("rows")
        out[key] = (
            fine.filter(pl.col("rows") >= MIN_ROWS).select(*CELL, p=share),
            coarse.select("spare", p_spare=share),
        )
    return out


def predict(tables: dict, view: pl.DataFrame, walk: str, h: int) -> np.ndarray:
    fine, coarse = tables[(walk, h)]
    return (
        cells(view, h)
        .join(fine, on=CELL, how="left", maintain_order="left")
        .join(coarse, on="spare", how="left", maintain_order="left")
        .select(pl.coalesce("p", "p_spare", (pl.col("spare") >= 0).cast(pl.Float64)))
        .to_series()
        .to_numpy()
    )


def brier_day(tables: dict, frame: pl.DataFrame, day: date) -> list[pl.DataFrame]:
    parts = []
    for h in HORIZONS:
        live = live_view(frame.filter(pl.col(f"live_ok_{h}")))
        for subset, walk in VIEWS:
            view = view_at(live, subset, walk)
            if view.is_empty():
                continue
            parts.append(
                aggregate(view["held"].to_numpy(), predict(tables, view, walk, h)).with_columns(
                    model=pl.lit(NAME),
                    subset=pl.lit(subset),
                    walk=pl.lit(walk),
                    day=pl.lit(day),
                    minutes=pl.lit(h, dtype=pl.Int32),
                )
            )
    return parts


def decision_day(tables: dict, frame: pl.DataFrame, day: date) -> list[dict]:
    out = []
    for s in SUBSETS:
        for h in HORIZONS:
            view = subset_view(live_view(frame.filter(pl.col(f"live_ok_{h}"))), s)
            if view.is_empty():
                continue
            held = view["held"].to_numpy()
            p = predict(tables, view, WALK_OF[s], h)
            for k in COSTS:
                warned = p < cut_off(k)
                out.append(
                    {
                        "subset": s,
                        "minutes": h,
                        "day": day,
                        "method": f"{NAME} k={k}",
                        "rows": view.height,
                        "false_alarm": int((warned & held).sum()),
                        "false_comfort": int((~warned & ~held).sum()),
                    }
                )
    return out


def hold_day(tables: dict, frame: pl.DataFrame, day: date) -> list[dict]:
    out = []
    for s in SUBSETS:
        view = subset_view(live_view(all_live(frame)), s)
        if view.is_empty():
            continue
        p = {h: predict(tables, view, WALK_OF[s], h) for h in HORIZONS}
        w = {h: p[h] < cut_off(hold.K) for h in HORIZONS} | {"sure": p[20] < cut_off(hold.SURE)}
        rows = view.select("held", *[pl.col(f"live_lead_{h}").alias(f"lead_{h}") for h in HORIZONS])
        for rule in hold.RULES:
            out.append(
                {"subset": s, "method": NAME, "rule": rule, "day": day} | hold.counts(rows, w, rule)
            )
    return out


def loss_frame(frame: pl.DataFrame, **columns) -> pl.DataFrame:
    return frame.select(
        "method",
        pl.col("day").cast(pl.String),
        pl.col("rows").cast(pl.Float64),
        **columns,
    )


def brier_losses(days_table: pl.DataFrame) -> pl.DataFrame:
    summed = days_table.group_by("model", "subset", "walk", "minutes", "day").agg(
        pl.col("rows", "sse").sum()
    )
    return loss_frame(
        summed.rename({"model": "method"}),
        measure=pl.lit("Brier score"),
        what=pl.concat_str("subset", pl.lit(" rows, walk "), "walk"),
        minutes=pl.col("minutes").cast(pl.Int64),
        loss=pl.col("sse").cast(pl.Float64),
    )


def cost_losses(decision_days: pl.DataFrame) -> pl.DataFrame:
    parts = []
    for k in COSTS:
        named = {
            f"buffered k={k}": "feed",
            f"{NAME} k={k}": NAME,
            f"model k={k}": "model",
        }
        parts.append(
            loss_frame(
                decision_days.filter(pl.col("method").is_in(list(named))).with_columns(
                    pl.col("method").replace(named)
                ),
                measure=pl.lit("Cost per 1000"),
                what=pl.concat_str("subset", pl.lit(f" rows, cost {k}")),
                minutes=pl.col("minutes").cast(pl.Int64),
                loss=1000.0 * cost(k, pl.col("false_comfort"), pl.col("false_alarm")),
            )
        )
    return pl.concat(parts)


def hold_losses(hold_days: pl.DataFrame) -> pl.DataFrame:
    return loss_frame(
        hold_days.with_columns(pl.col("method").replace({"buffered": "feed"})),
        measure=pl.lit("Cost per 1000, one alert"),
        what=pl.concat_str("subset", pl.lit(" rows, "), "rule"),
        minutes=pl.lit(0, dtype=pl.Int64),
        loss=1000.0 * cost(hold.K, pl.col("missed_unalerted"), pl.col("needless")),
    )


def all_losses(brier: pl.DataFrame, decisions: pl.DataFrame, holds: pl.DataFrame):
    parts = [brier_losses(brier), cost_losses(decisions), hold_losses(holds)]
    return pl.concat(parts).sort(*KEYS, maintain_order=True)


def compare(losses: pl.DataFrame, count: int, seed: int) -> list[dict]:
    days = sorted(losses["day"].unique())
    boot = draws(1, len(days), count, seed)[1]
    out = []
    for key in losses.select(KEYS).unique(maintain_order=True).iter_rows():
        picked = losses
        for column, value in zip(KEYS, key, strict=True):
            picked = picked.filter(pl.col(column) == value)
        by = {m: picked.filter(pl.col("method") == m).sort("day") for m in ("feed", NAME, "model")}
        rows = by["model"]["rows"].to_numpy()
        for name, frame in by.items():
            if frame["day"].to_list() != days or (frame["rows"].to_numpy() != rows).any():
                raise ValueError(f"{key}: {name} was not scored on the same rows as the model")
        feed, tab, mod = (by[m]["loss"].to_numpy() for m in ("feed", NAME, "model"))
        d = bootstrap(mod, tab, rows, boot)
        out.append(
            dict(zip(KEYS, key, strict=True))
            | {
                "feed": feed.sum() / rows.sum(),
                "table": tab.sum() / rows.sum(),
                "model": mod.sum() / rows.sum(),
                "gain_vs_feed": (feed.sum() - mod.sum()) / feed.sum(),
                "gain_vs_table": (tab.sum() - mod.sum()) / tab.sum(),
                "table_minus_model": -d["difference"],
                "low": -d["high"],
                "high": -d["low"],
                "days_model_lower": d["days_first_lower"],
            }
        )
    return out


def wide(rows: list[dict]) -> str:
    with pl.Config(tbl_width_chars=250, tbl_rows=-1, tbl_cols=-1, fmt_str_lengths=60):
        return table(rows)


def loss_report(losses: pl.DataFrame, count: int, seed: int) -> str:
    rows = compare(losses, count, seed)
    parts = []
    for measure in dict.fromkeys(r["measure"] for r in rows):
        digits = 6 if measure == "Brier score" else 2
        feed = "yes/no feed" if measure == "Brier score" else "buffered feed"
        parts += [
            f"{measure}: {feed}, feed table and model; low and high bound table minus model "
            f"from {count} draws of days",
            wide(
                [
                    {
                        "what": r["what"],
                        **({"minutes": r["minutes"]} if r["minutes"] else {}),
                        **{c: f"{r[c]:.{digits}f}" for c in ("feed", "table", "model")},
                        **{c: f"{r[c]:.4f}" for c in ("gain_vs_feed", "gain_vs_table")},
                        **{c: f"{r[c]:.{digits}f}" for c in ("table_minus_model", "low", "high")},
                        "days_model_lower": r["days_model_lower"],
                    }
                    for r in rows
                    if r["measure"] == measure
                ]
            ),
            "",
        ]
    return "\n".join(parts)


def alert_report(hold_days: pl.DataFrame) -> str:
    parts = []
    for s in SUBSETS:
        totals = hold.summary(hold_days, s)
        if totals.is_empty():
            continue
        picked = totals.filter(pl.col("rule") == hold.CHOSEN).select(
            "method",
            "alerts_per_1000",
            "needless_per_1000",
            "missed_unalerted_per_1000",
            "cost_per_1000",
            "minutes_per_miss",
        )
        parts += [f"Alerts on {s} rows, {hold.CHOSEN}", wide(picked.to_dicts()), ""]
    return "\n".join(parts)


def earlier(results: Path) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    def read(number: str) -> pl.DataFrame:
        return pl.read_csv(results / number / "days.csv", infer_schema_length=None)

    named = pl.col("model").replace({"walk": "model"})
    kept = pl.col("model").is_in(["feed", "walk"])
    brier = pl.concat(
        [
            read("0018").filter(kept & (pl.col("subset") == "all")).select(BRIER_COLUMNS),
            read("0019")
            .filter(kept & (pl.col("pair") == "rail") & (pl.col("walk").cast(pl.String) == "180"))
            .with_columns(pl.col("walk").cast(pl.String))
            .rename({"pair": "subset"})
            .select(BRIER_COLUMNS),
        ],
        how="vertical_relaxed",
    ).with_columns(named)
    decisions = (
        read("0020")
        .filter(
            (pl.col("table") == "decision")
            & pl.col("measure").is_in(["rows", "false_alarm", "false_comfort"])
        )
        .pivot(on="measure", index=["subset", "minutes", "day", "method"], values="value")
    )
    return brier, decisions, read("0022")


def reliability(days_table: pl.DataFrame, subset: str, walk: str, h: int) -> pl.DataFrame:
    return (
        days_table.filter(
            (pl.col("subset") == subset) & (pl.col("walk") == walk) & (pl.col("minutes") == h)
        )
        .filter(pl.col("model") != "feed")
        .group_by("model", "tenth")
        .agg(pl.col("rows", "sum_p", "held").sum())
        .select(
            "model",
            group=pl.col("tenth") / 10,
            rows=pl.col("rows"),
            gap=(100 * (pl.col("held") - pl.col("sum_p")) / pl.col("rows")).round(2),
        )
        .sort("model")
        .pivot(on="model", index="group", values=["rows", "gap"])
        .sort("group")
    )


def report(
    brier: pl.DataFrame, decisions: pl.DataFrame, holds: pl.DataFrame, count: int, seed: int
) -> str:
    parts = [loss_report(all_losses(brier, decisions, holds), count, seed), alert_report(holds)]
    for subset, walk in WALK_OF.items():
        parts += [
            f"Share held minus predicted in points, {subset} rows, walk {walk}, 5 minutes",
            table(reliability(brier, subset, walk, 5).to_dicts()),
            "",
        ]
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Score the feed's forecast as a probability.")
    parser.add_argument("train", help="day range, e.g. 2026-11-18..2026-11-24")
    parser.add_argument("test", nargs="+")
    parser.add_argument("--draws", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--data", type=Path, default=Path("../data/datasets/transfers"))
    parser.add_argument("--results", type=Path, default=Path("../docs/experiments"))
    parser.add_argument("--days-table", type=Path, required=True)
    args = parser.parse_args(argv)

    first, last = parse_range(args.train)[0], parse_range(args.train)[-1]
    train_days = days_between(first, last)
    test_days = [d for text in args.test for d in parse_range(text)]
    tables = fit(args.data, train_days)
    briers, decisions, holds = [], [], []
    for d in test_days:
        frame = read_day(args.data, d)
        briers += brier_day(tables, frame, d)
        decisions += decision_day(tables, frame, d)
        holds += hold_day(tables, frame, d)

    old_brier, old_decisions, old_holds = earlier(args.results)
    brier = pl.concat(briers).with_columns(pl.col("day").cast(pl.String))
    decision = pl.DataFrame(decisions).with_columns(pl.col("day").cast(pl.String))
    holding = pl.DataFrame(holds).with_columns(pl.col("day").cast(pl.String))
    all_brier = pl.concat([old_brier, brier.select(old_brier.columns)], how="vertical_relaxed")
    all_holds = pl.concat([old_holds, holding.select(old_holds.columns)], how="vertical_relaxed")

    args.days_table.parent.mkdir(parents=True, exist_ok=True)
    pl.concat(
        [
            brier.with_columns(table=pl.lit("brier")),
            decision.with_columns(table=pl.lit("decision")),
            holding.with_columns(table=pl.lit("hold")),
        ],
        how="diagonal_relaxed",
    ).sort("table", "subset", "walk", "method", "rule", "day", "minutes", "tenth").write_csv(
        args.days_table
    )

    print(f"Table from {first} to {last}, cells with at least {MIN_ROWS} rows:")
    print(", ".join(f"{h} min {tables[('listed', h)][0].height}" for h in HORIZONS))
    print("Test days " + ", ".join(d.isoformat() for d in test_days))
    print()
    all_decisions = pl.concat([old_decisions, decision], how="diagonal_relaxed")
    print(report(all_brier, all_decisions, all_holds, args.draws, args.seed), end="")


if __name__ == "__main__":
    main()
