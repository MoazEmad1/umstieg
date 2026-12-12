import random
from datetime import UTC, date, datetime, timedelta

import polars as pl
import pytest
from test_model import row

from umstieg.live import all_live, live_view, main, moments, quantiles, shift_counts


def live_row(held, gap, live_gap, lead=300, ok=True, a_feed=True, a_feed_live=False):
    r = row(held, gap, from_feed=a_feed)
    for h in (5, 10, 20):
        r[f"forecast_gap_live_{h}"] = live_gap
        r[f"a_from_feed_live_{h}"] = a_feed_live
        r[f"b_from_feed_live_{h}"] = a_feed_live
        r[f"live_ok_{h}"] = ok
        r[f"live_lead_{h}"] = lead
    return r


def test_live_view_swaps_in_the_live_forecasts_and_the_feed_verdict():
    frame = pl.DataFrame([live_row(True, gap=300, live_gap=100)]).with_columns(feed_5=pl.lit(1.0))

    out = live_view(frame).row(0, named=True)

    assert out["forecast_gap_5"] == 100
    assert out["a_from_feed_5"] is False
    assert out["feed_5"] == 0.0
    assert out["feed_20"] == 0.0


def test_training_keeps_only_rows_with_a_live_moment_at_every_horizon():
    rows = [live_row(True, 300, 300), live_row(True, 300, 300)]
    rows[1]["live_ok_20"] = False

    assert all_live(pl.DataFrame(rows)).height == 1


def test_moments_count_later_and_earlier_live_moments_on_kept_rows():
    frame = pl.DataFrame(
        [
            live_row(True, 300, 300, lead=240),
            live_row(True, 300, 300, lead=300),
            live_row(True, 300, 300, lead=420, a_feed=False, a_feed_live=True),
            live_row(True, 300, 300, lead=-30, ok=False),
        ]
    )

    m = moments(frame, 5)

    assert m == {
        "rows": 4,
        "left_out": 1,
        "later": 1,
        "earlier": 1,
        "a_feed_old": 2,
        "a_feed_live": 1,
        "b_feed_old": 2,
        "b_feed_live": 1,
    }


def test_quantiles_read_the_shift_histogram():
    frame = pl.DataFrame([live_row(True, 300, 300, lead=300 - s) for s in range(-50, 50)])

    q = quantiles(shift_counts(frame, 5))

    assert q[3] == pytest.approx(-1, abs=1)
    assert q[0] == -50
    assert q[-1] == 48


def write_days(path, first, last, rows_per_day=300):
    rng = random.Random(7)
    day = first
    while day <= last:
        rows = []
        base = datetime(day.year, day.month, day.day, 5, 0, tzinfo=UTC)
        for i in range(rows_per_day):
            gap = rng.randint(-200, 700)
            actual = gap + rng.choice([-120, -60, 0, 0, 0, 60])
            r = live_row(
                actual >= 180,
                gap,
                gap + rng.choice([-60, 0, 60]),
                lead=rng.choice([240, 300, 360]),
                ok=i % 50 != 0,
            )
            r["route"] = None
            r["a_route_id"] = f"A{i % 3}"
            r["a_mode"] = rng.choice(["Bus", "S-Bahn"])
            r["hour"] = (base + timedelta(minutes=3 * i)).hour
            rows.append(r)
        pl.DataFrame(rows).drop("route").write_parquet(path / f"{day.isoformat()}.parquet")
        day += timedelta(days=1)


def test_main_scores_every_model_on_the_same_live_rows(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    write_days(data, date(2026, 11, 7), date(2026, 11, 26))
    out_table = tmp_path / "out" / "days.csv"

    main(
        [
            "2026-11-18",
            "2026-11-24",
            "2026-11-14..2026-11-15",
            "2026-11-25",
            "--train-rows",
            "600",
            "--draws",
            "50",
            "--data",
            str(data),
            "--days-table",
            str(out_table),
        ]
    )
    out = capsys.readouterr().out
    written = pl.read_csv(out_table)

    for model in ("feed_old", "feed_live", "model_old", "model_live", "model_old_on_live"):
        picked = written.filter((pl.col("model") == model) & (pl.col("minutes") == 5))
        assert picked["rows"].sum() == 3 * 294
    all_rows = written.filter((pl.col("model") == "model_old_all") & (pl.col("minutes") == 5))
    assert all_rows["rows"].sum() == 3 * 300
    assert "live rows: old model minus live model" in out
    assert "Reliability by type of day, model_live at 5 minutes" in out
