from datetime import date

import numpy as np
import polars as pl
import pytest
from test_modes import with_modes
from test_walk import write_days

from umstieg.baselines import HORIZONS, days_between
from umstieg.decision import subset_view, training
from umstieg.engine import model as engine_model
from umstieg.live import all_live, live_view
from umstieg.repair import running_max
from umstieg.walk import day_frame


def test_a_saved_model_scores_like_the_one_in_memory(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    write_days(data, date(2026, 11, 7), date(2026, 11, 26))
    with_modes(data)
    out = tmp_path / "engine"
    monkeypatch.setattr(engine_model, "commit", lambda: "abc")

    engine_model.main(
        ["2026-11-18", "2026-11-24", "--train-rows", "600", "--data", str(data), "--out", str(out)]
    )
    saved = engine_model.load(out)
    fitted, floor, _, _ = training(
        data, days_between(date(2026, 11, 18), date(2026, 11, 24)), 7, 600, 0
    )

    view = subset_view(live_view(all_live(day_frame(data, date(2026, 11, 25), 7))), "all")
    for h in HORIZONS:
        a = running_max(saved["fitted"], view, "free", h, saved["floor"][h])
        b = running_max(fitted, view, "free", h, floor[h])
        assert np.array_equal(a, b)
    assert saved["facts"]["commit"] == "abc"
    assert saved["facts"]["train_first"] == "2026-11-18"
    assert {m["k"] for m in saved["facts"]["margins"]} == {1, 3, 9}


def test_loading_refuses_another_scikit_learn(tmp_path, monkeypatch):
    engine_model.save(tmp_path, {}, {h: 0.0 for h in HORIZONS}, {}, {})
    monkeypatch.setattr(engine_model.sklearn, "__version__", "0.0.1")

    with pytest.raises(RuntimeError, match="scikit-learn"):
        engine_model.load(tmp_path)


def test_history_tables_match_predict_day():
    from umstieg.baselines import history_tables, predict_day, with_history

    rows = pl.DataFrame(
        {
            "day": [date(2026, 11, 17)] * 3 + [date(2026, 11, 18)],
            "day_type": ["weekday"] * 4,
            "a_route_id": ["a"] * 4,
            "from_stop_id": ["s"] * 4,
            "b_route_id": ["b"] * 4,
            "b_last_stop_id": ["e"] * 4,
            "to_stop_id": ["t"] * 4,
            "a_mode": ["Bus"] * 4,
            "b_mode": ["Tram"] * 4,
            "slack": [60, 70, 80, 90],
            "held": [True, False, True, True],
            **{f"forecast_gap_{h}": [200] * 4 for h in HORIZONS},
            "min_transfer_time": [180] * 4,
        }
    )
    day = date(2026, 11, 18)
    tables = history_tables(rows.filter(pl.col("day") < day), day)

    assert with_history(rows.filter(pl.col("day") == day), tables).equals(predict_day(rows, day, 7))
