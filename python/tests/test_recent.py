import random
from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest
from test_model import row

from umstieg.model import features, fit
from umstieg.recent import RECENT, events, main, recent, window
from umstieg.repair import running_max, slack_cuts

START = datetime(2026, 11, 20, 8, 0, tzinfo=UTC)


def at(minutes):
    return START + timedelta(minutes=minutes)


def past_rows(rows):
    return pl.DataFrame(
        rows, schema=["a_arr", "b_dep", "actual_gap", "forecast_gap_5", "a_mode"], orient="row"
    )


def test_window_counts_only_connections_over_10_to_70_minutes_before():
    over = np.array([0, 100, 599, 600, 601, 3600], dtype=np.int64)
    miss = np.array([1, 1, 0, 1, 1, 0])
    t = np.array([4200, 4801])

    share, n = window(over, miss, t)

    assert n.tolist() == [6, 2]
    assert share[0] == pytest.approx(4 / 6)
    assert share[1] == pytest.approx(1 / 2)


def test_a_connection_is_over_only_when_both_events_are(tmp_path):
    past = past_rows(
        [
            (at(-30), at(-25), 300, 300, "Bus"),
            (at(-30), at(-5), 300, 200, "Bus"),
            (at(-8), at(-40), -1920, 60, "Bus"),
        ]
    )
    past.write_parquet(tmp_path / "2026-11-20.parquet")

    out = events(tmp_path, date(2026, 11, 20))
    query = pl.DataFrame({"a_arr": [at(5)], "a_mode": ["Bus"]})
    result = recent(query, out).row(0, named=True)

    assert result["recent_all_n_5"] == 1
    assert result["recent_all_5"] == 0.0


def test_a_row_never_counts_itself(tmp_path):
    rows = [(at(20), at(-60), -4800, 0, "Bus")]
    past_rows(rows).write_parquet(tmp_path / "2026-11-20.parquet")

    query = pl.DataFrame({"a_arr": [at(20)], "a_mode": ["Bus"]})
    result = recent(query, events(tmp_path, date(2026, 11, 20))).row(0, named=True)

    assert result["recent_all_n_5"] == 0
    assert result["recent_all_n_20"] == 0


def test_mode_share_uses_only_the_same_mode(tmp_path):
    past_rows(
        [
            (at(-30), at(-28), 300, 100, "Bus"),
            (at(-30), at(-28), 300, 300, "Tram"),
            (at(-31), at(-29), 300, 300, "Tram"),
        ]
    ).write_parquet(tmp_path / "2026-11-20.parquet")

    query = pl.DataFrame({"a_arr": [at(5), at(5)], "a_mode": ["Bus", "Tram"]})
    out = recent(query, events(tmp_path, date(2026, 11, 20)))

    assert out["recent_all_5"].to_list() == pytest.approx([1 / 3, 1 / 3])
    assert out["recent_mode_5"].to_list() == pytest.approx([1.0, 0.0])
    assert out["recent_mode_n_5"].to_list() == [1, 2]


def test_rows_without_a_mode_form_their_own_group(tmp_path):
    past_rows(
        [
            (at(-30), at(-28), 300, 100, None),
            (at(-30), at(-28), 300, 300, "Tram"),
        ]
    ).write_parquet(tmp_path / "2026-11-20.parquet")

    query = pl.DataFrame({"a_arr": [at(5), at(5)], "a_mode": [None, "Tram"]})
    out = recent(query, events(tmp_path, date(2026, 11, 20)))

    assert out["recent_mode_5"].to_list() == pytest.approx([1.0, 0.0])
    assert out["recent_mode_n_5"].to_list() == [1, 1]


def test_window_reaches_into_the_previous_day(tmp_path):
    midnight = datetime(2026, 11, 20, 0, 0, tzinfo=UTC)
    past_rows(
        [(midnight - timedelta(minutes=20), midnight - timedelta(minutes=18), 300, 0, "Bus")]
    ).write_parquet(tmp_path / "2026-11-19.parquet")
    past_rows([(midnight + timedelta(minutes=6), midnight, 300, 300, "Bus")]).write_parquet(
        tmp_path / "2026-11-20.parquet"
    )

    query = pl.DataFrame({"a_arr": [midnight + timedelta(minutes=20)], "a_mode": ["Bus"]})
    result = recent(query, events(tmp_path, date(2026, 11, 20))).row(0, named=True)

    assert result["recent_all_n_5"] == 1
    assert result["recent_all_5"] == 1.0


def scored(n, rng):
    rows = []
    for _ in range(n):
        gap = rng.randint(-200, 700)
        r = row(rng.random() < (0.9 if gap >= 180 else 0.3), gap)
        for h in (5, 10, 20):
            r[f"recent_all_{h}"] = rng.random()
            r[f"recent_all_n_{h}"] = rng.randint(0, 50)
            r[f"recent_mode_{h}"] = rng.random()
            r[f"recent_mode_n_{h}"] = rng.randint(0, 50)
        rows.append(r)
    return pl.DataFrame(rows).with_columns(
        day_type=pl.lit("weekday"),
        history=pl.lit(0.8),
        history_n=pl.lit(25, dtype=pl.Int64),
        history_level=pl.lit("connection, same kind of day"),
    )


def test_extra_inputs_reach_the_model_and_keep_the_slack_first():
    frame = scored(400, random.Random(4))

    x = features(frame, 10, RECENT)
    fitted = fit(frame, 0, kinds=("free",), extra=RECENT)
    p = running_max(fitted, frame, "free", 10, -600)

    assert x.columns[0] == "forecast_slack"
    assert "recent_mode_n" in x.columns
    assert fitted["models"][("free", 10)].n_features_in_ == len(x.columns)
    assert p.shape == (400,)
    assert max(slack_cuts(fitted["models"][("free", 10)])) > 1


def write_days(path, first, last, rows_per_day=300):
    rng = random.Random(5)
    day = first
    while day <= last:
        rows = []
        base = datetime(day.year, day.month, day.day, 5, 0, tzinfo=UTC)
        for i in range(rows_per_day):
            gap = rng.randint(-200, 700)
            actual = gap + rng.choice([-120, -60, 0, 0, 0, 60])
            r = row(actual >= 180, gap, route=f"A{i % 3}", a_mode=rng.choice(["Bus", "S-Bahn"]))
            arrival = base + timedelta(minutes=3 * i)
            r["a_arr"] = arrival
            r["b_dep"] = arrival + timedelta(seconds=actual)
            r["actual_gap"] = actual
            r["hour"] = arrival.hour
            rows.append(r)
        pl.DataFrame(rows).write_parquet(path / f"{day.isoformat()}.parquet")
        day += timedelta(days=1)


def test_main_scores_both_models_on_the_same_rows(tmp_path, capsys):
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

    assert set(written["model"]) == {"without", "with"}
    for model in ("without", "with"):
        picked = written.filter((pl.col("model") == model) & (pl.col("minutes") == 5))
        assert picked["rows"].sum() == 3 * 300
    assert "Calibration slope per day at 20 minutes" in out
    assert "Reliability by type of day, with at 5 minutes" in out
