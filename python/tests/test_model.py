import math
import random
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from umstieg.model import CATEGORICAL, NUMERIC, Encoder, boosting, features, log_loss, main


def row(held, gap, slack=150, a_mode="Bus", b_mode="Tram", route="A1", from_feed=True):
    out = {
        "a_route_id": route,
        "from_stop_id": "X",
        "b_route_id": "B1",
        "b_last_stop_id": "T",
        "to_stop_id": "Y",
        "a_mode": a_mode,
        "b_mode": b_mode,
        "slack": slack,
        "min_transfer_time": 180,
        "walk_from_timetable": False,
        "hour": 8,
        "held": held,
    }
    for h in (5, 10, 20):
        out[f"forecast_gap_{h}"] = gap
        out[f"a_from_feed_{h}"] = from_feed
        out[f"b_from_feed_{h}"] = from_feed
    return out


def scored_frame(rows):
    return pl.DataFrame(rows).with_columns(
        day_type=pl.lit("weekday"),
        history=pl.lit(0.8),
        history_n=pl.lit(25, dtype=pl.Int64),
        history_level=pl.lit("connection, same kind of day"),
    )


def test_features_use_the_horizon_columns():
    r = row(True, gap=300)
    r["forecast_gap_20"] = 100
    r["a_from_feed_20"] = False
    frame = scored_frame([r])

    five = features(frame, 5).row(0, named=True)
    twenty = features(frame, 20).row(0, named=True)

    assert five["forecast_slack"] == 120
    assert twenty["forecast_slack"] == -80
    assert five["a_from_feed"] == 1
    assert twenty["a_from_feed"] == 0
    assert list(features(frame, 5).columns) == NUMERIC + CATEGORICAL


def test_encoder_turns_unseen_categories_into_missing():
    train = features(scored_frame([row(True, 300, b_mode="Tram")]), 5)
    test = features(scored_frame([row(True, 300, b_mode="Ferry")]), 5)

    x = Encoder(train).matrix(test)

    b_mode = len(NUMERIC) + CATEGORICAL.index("b_mode")
    a_mode = len(NUMERIC) + CATEGORICAL.index("a_mode")
    assert math.isnan(x[0, b_mode])
    assert x[0, a_mode] == 0


def test_boosting_never_lowers_the_probability_for_more_slack():
    rng = random.Random(1)
    rows = []
    for _ in range(3000):
        gap = rng.randint(-300, 900)
        held = rng.random() < (0.9 if gap >= 180 else 0.3)
        if rng.random() < 0.05:
            held = not held
        rows.append(row(held, gap, a_mode=rng.choice(["Bus", "Tram"])))
    frame = scored_frame(rows)
    train = features(frame, 5)
    encoder = Encoder(train)
    model = boosting(0).fit(encoder.matrix(train), frame["held"].to_numpy())

    grid = features(scored_frame([row(True, g) for g in range(-300, 901, 30)]), 5)
    p = model.predict_proba(encoder.matrix(grid))[:, 1]

    assert np.all(np.diff(p) >= -1e-12)
    assert p[-1] > p[0]


def test_log_loss():
    frame = pl.DataFrame({"p": [0.5, 1.0], "held": [True, False]})

    assert log_loss(frame, "p") == pytest.approx((math.log(2) - math.log(1e-6)) / 2)


def test_main_refuses_overlapping_days(tmp_path):
    with pytest.raises(SystemExit):
        main(["2026-11-18", "2026-11-25", "2026-11-25", "2026-11-26", "--data", str(tmp_path)])


def write_days(tmp_path, first, last, rows_per_day=200):
    rng = random.Random(2)
    day = first
    while day <= last:
        rows = []
        for i in range(rows_per_day):
            gap = rng.randint(-200, 700)
            held = rng.random() < (0.92 if gap >= 180 else 0.35)
            rows.append(row(held, gap, route=f"A{i % 3}", a_mode=rng.choice(["Bus", "S-Bahn"])))
        pl.DataFrame(rows).write_parquet(tmp_path / f"{day.isoformat()}.parquet")
        day += timedelta(days=1)


def test_main_trains_on_training_days_and_reports(tmp_path, capsys):
    write_days(tmp_path, date(2026, 11, 11), date(2026, 11, 26))

    main(
        [
            "2026-11-18",
            "2026-11-24",
            "2026-11-25",
            "2026-11-26",
            "--train-rows",
            "700",
            "--data",
            str(tmp_path),
        ]
    )
    out = capsys.readouterr().out

    assert "Training days 2026-11-18 to 2026-11-24" in out
    assert "All test rows: 400" in out
    assert "Reliability, boosting at 20 minutes" in out
    sampled = int(out.split("Training days")[1].split(",")[1].split()[0])
    assert 600 <= sampled <= 800
