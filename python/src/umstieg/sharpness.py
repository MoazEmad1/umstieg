import argparse
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from umstieg.baselines import HORIZONS, day_type, days_between, load, predict_day, table
from umstieg.model import SOURCE_COLUMNS
from umstieg.repair import running_max
from umstieg.weekend import fit_on

MISS_SECONDS = 60
LOW, HIGH = 0.05, 0.95
CLIP = 1e-4
BLOCKS = ((5, 9), (10, 14), (15, 19), (20, 23))


def block_of(hour: pl.Expr) -> pl.Expr:
    expr = pl.lit(None, dtype=pl.String)
    for first, last in reversed(BLOCKS):
        expr = (
            pl.when(hour.is_between(first, last))
            .then(pl.lit(f"{first:02d}-{last:02d}"))
            .otherwise(expr)
        )
    return expr


def missed(h: int) -> pl.Expr:
    return (pl.col("actual_gap") - pl.col(f"forecast_gap_{h}")).abs() >= MISS_SECONDS


def logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, CLIP, 1 - CLIP)
    return np.log(p / (1 - p))


def calibration_fit(p: np.ndarray, held: np.ndarray, steps: int = 50) -> tuple[float, float]:
    x = logit(p)
    y = held.astype(float)
    design = np.column_stack([np.ones_like(x), x])
    beta = np.array([0.0, 1.0])
    for _ in range(steps):
        q = 1 / (1 + np.exp(-(design @ beta)))
        w = q * (1 - q)
        hessian = design.T @ (design * w[:, None])
        step = np.linalg.solve(hessian, design.T @ (y - q))
        beta = beta + step
        if np.max(np.abs(step)) < 1e-10:
            break
    return float(beta[0]), float(beta[1])


def middle(p: np.ndarray) -> np.ndarray:
    return (p >= LOW) & (p <= HIGH)


def unit_stats(p: np.ndarray, held: np.ndarray, miss: np.ndarray) -> dict:
    inside = middle(p)
    a, b = calibration_fit(p[inside], held[inside]) if inside.sum() >= 10 else (np.nan, np.nan)
    return {
        "rows": int(len(p)),
        "miss_share": float(miss.mean()) if len(p) else np.nan,
        "slope_rows": int(inside.sum()),
        "intercept": a,
        "slope": b,
    }


def ceiling(p: np.ndarray, held: np.ndarray) -> tuple[float, float]:
    y = held.astype(float)
    inside = middle(p)
    a, b = calibration_fit(p[inside], held[inside])
    fixed = p.copy()
    fixed[inside] = 1 / (1 + np.exp(-(a + b * logit(p[inside]))))
    return float(np.sum((p - y) ** 2)), float(np.sum((fixed - y) ** 2))


def test_frame(data_dir: Path, day: date, history_days: int) -> pl.DataFrame:
    window = days_between(day - timedelta(days=history_days), day)
    rows = load(data_dir, window, SOURCE_COLUMNS + ["actual_gap"])
    return predict_day(rows, day, history_days)


def units(frame: pl.DataFrame, p: np.ndarray, h: int) -> list[dict]:
    held = frame["held"].to_numpy()
    miss = frame.select(missed(h)).to_series().to_numpy()
    blocks = frame.select(block_of(pl.col("hour"))).to_series().to_numpy()
    sse_model, sse_ceiling = ceiling(p, held)
    out = [
        {
            "block": "all",
            **unit_stats(p, held, miss),
            "sse_model": sse_model,
            "sse_ceiling": sse_ceiling,
        }
    ]
    for first, last in BLOCKS:
        name = f"{first:02d}-{last:02d}"
        pick = blocks == name
        out.append(
            {
                "block": name,
                **unit_stats(p[pick], held[pick], miss[pick]),
                "sse_model": None,
                "sse_ceiling": None,
            }
        )
    return out


def references(data_dir: Path, days: list[date]) -> pl.DataFrame:
    columns = ["actual_gap", "hour"] + [f"forecast_gap_{h}" for h in HORIZONS]
    rows = load(data_dir, days, columns).with_columns(block=block_of(pl.col("hour")))
    parts = []
    for h in HORIZONS:
        flagged = rows.with_columns(miss=missed(h))
        whole = flagged.group_by("day_type").agg(ref_miss=pl.col("miss").mean())
        parts.append(whole.with_columns(block=pl.lit("all"), minutes=pl.lit(h)))
        by_block = (
            flagged.filter(pl.col("block").is_not_null())
            .group_by("day_type", "block")
            .agg(ref_miss=pl.col("miss").mean())
        )
        parts.append(by_block.with_columns(minutes=pl.lit(h)))
    return pl.concat(parts, how="diagonal").select("day_type", "block", "minutes", "ref_miss")


def spearman(x: np.ndarray, y: np.ndarray) -> float:
    if len(x) < 3:
        return float("nan")
    rx = pl.Series(x).rank("average").to_numpy()
    ry = pl.Series(y).rank("average").to_numpy()
    return float(np.corrcoef(rx, ry)[0, 1])


def pearson(x: np.ndarray, y: np.ndarray) -> float:
    if len(x) < 3:
        return float("nan")
    return float(np.corrcoef(x, y)[0, 1])


def within_day(blocks: pl.DataFrame) -> pl.DataFrame:
    return blocks.with_columns(
        miss_within=pl.col("miss_share") - pl.col("miss_share").mean().over("day", "minutes"),
        rel_within=pl.col("rel_miss") - pl.col("rel_miss").mean().over("day", "minutes"),
        slope_within=pl.col("slope") - pl.col("slope").mean().over("day", "minutes"),
    )


def fmt(frame: pl.DataFrame) -> list[dict]:
    rows = []
    for r in frame.iter_rows(named=True):
        rows.append({k: f"{v:.4f}" if isinstance(v, float) else v for k, v in r.items()})
    return rows


def report(table_: pl.DataFrame) -> str:
    parts = []
    for h in HORIZONS:
        days = table_.filter((pl.col("block") == "all") & (pl.col("minutes") == h)).sort("day")
        weekdays = days.filter(pl.col("day_type") == "weekday")
        blocks = within_day(
            table_.filter((pl.col("block") != "all") & (pl.col("minutes") == h))
        ).sort("day", "block")
        miss, rel, slope = (days[c].to_numpy() for c in ("miss_share", "rel_miss", "slope"))
        sse_model, sse_ceiling, rows = (days[c].sum() for c in ("sse_model", "sse_ceiling", "rows"))
        shown = [
            "day",
            "day_type",
            "rows",
            "miss_share",
            "rel_miss",
            "slope_rows",
            "intercept",
            "slope",
        ]
        parts += [
            f"Days at {h} minutes",
            table(fmt(days.select(shown))),
            f"Spearman, miss share and slope, all days: {spearman(miss, slope):.3f}",
            f"Spearman, relative miss share and slope, all days: {spearman(rel, slope):.3f}",
            "Spearman, miss share and slope, weekdays: "
            f"{spearman(weekdays['miss_share'].to_numpy(), weekdays['slope'].to_numpy()):.3f}",
            "Pearson, within-day miss share and slope, blocks: "
            f"{pearson(blocks['miss_within'].to_numpy(), blocks['slope_within'].to_numpy()):.3f}",
            "Pearson, within-day relative miss share and slope, blocks: "
            f"{pearson(blocks['rel_within'].to_numpy(), blocks['slope_within'].to_numpy()):.3f}",
            f"Brier, model: {sse_model / rows:.6f}, ceiling: {sse_ceiling / rows:.6f}, "
            f"gain: {(sse_model - sse_ceiling) / rows:.6f}",
            "",
            f"Blocks at {h} minutes",
            table(
                fmt(
                    blocks.select(
                        "day",
                        "day_type",
                        "block",
                        "rows",
                        "miss_share",
                        "rel_miss",
                        "slope_rows",
                        "slope",
                        "miss_within",
                        "slope_within",
                    )
                )
            ),
            "",
        ]
    return "\n".join(parts)


def parse_range(text: str) -> list[date]:
    first, _, last = text.partition("..")
    return days_between(date.fromisoformat(first), date.fromisoformat(last or first))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Relate the model's sharpness to forecast misses.")
    parser.add_argument("train_first", type=date.fromisoformat)
    parser.add_argument("train_last", type=date.fromisoformat)
    parser.add_argument("test", nargs="+", help="day ranges, e.g. 2026-11-14..2026-11-17")
    parser.add_argument("--history-days", type=int, default=7)
    parser.add_argument("--train-rows", type=int, default=4_000_000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--data", type=Path, default=Path("../data/datasets/transfers"))
    parser.add_argument("--units", type=Path, required=True)
    args = parser.parse_args(argv)

    train_days = days_between(args.train_first, args.train_last)
    test_days = [d for text in args.test for d in parse_range(text)]
    fitted, floor, _, rows = fit_on(
        args.data, train_days, args.history_days, args.train_rows, args.seed
    )
    rounds = ", ".join(str(fitted["models"][("free", h)].n_iter_) for h in HORIZONS)
    print(f"Training days {train_days[0]} to {train_days[-1]}, {rows} rows, rounds {rounds}")
    print("Test days " + ", ".join(d.isoformat() for d in test_days))
    print()

    records = []
    for d in test_days:
        frame = test_frame(args.data, d, args.history_days)
        for h in HORIZONS:
            p = running_max(fitted, frame, "free", h, floor[h])
            for unit in units(frame, p, h):
                records.append({"day": d, "day_type": day_type(d), "minutes": h, **unit})

    table_ = (
        pl.DataFrame(records)
        .join(references(args.data, train_days), on=["day_type", "block", "minutes"], how="left")
        .with_columns(rel_miss=pl.col("miss_share") - pl.col("ref_miss"))
        .sort("minutes", "day", "block")
    )
    args.units.parent.mkdir(parents=True, exist_ok=True)
    table_.write_csv(args.units)
    print(report(table_), end="")


if __name__ == "__main__":
    main()
