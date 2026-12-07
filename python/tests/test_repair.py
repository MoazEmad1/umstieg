from datetime import date
from types import SimpleNamespace

import numpy as np
from test_model import row, scored_frame, write_days

from umstieg.model import NUMERIC, features, fit, training_sample
from umstieg.repair import main, running_max


class Bumpy:
    _bin_mapper = SimpleNamespace(
        bin_thresholds_=[np.array([-600.0, -300.0, 0.0, 60.0, 120.0])],
        is_categorical_=np.zeros(0, dtype=np.uint8),
    )

    def predict_proba(self, x):
        slack = x[:, 0]
        p = np.select(
            [slack <= -600, slack <= 0, slack <= 60, slack <= 120],
            [0.7, 0.1, 0.5, 0.4],
            default=0.9,
        )
        return np.column_stack([1 - p, p])


class Plain:
    def matrix(self, frame):
        return frame.select(NUMERIC).to_numpy().astype(float)


def fake():
    return {"encoder": Plain(), "models": {("free", 5): Bumpy()}}


def frame_with(slacks):
    return scored_frame([row(True, s + 180) for s in slacks])


def test_running_max_never_goes_down():
    frame = frame_with([-700, -100, 30, 90, 200])

    out = running_max(fake(), frame, "free", 5)

    assert list(out) == [0.7, 0.7, 0.7, 0.7, 0.9]


def test_floor_cuts_off_the_thin_tail():
    frame = frame_with([-700, -100, 30, 90, 200])

    out = running_max(fake(), frame, "free", 5, floor=-500.0)

    assert list(out) == [0.1, 0.1, 0.5, 0.5, 0.9]


def test_real_model_is_monotonic(tmp_path):
    write_days(tmp_path, date(2026, 11, 11), date(2026, 11, 19))
    sample = training_sample(tmp_path, [date(2026, 11, 18), date(2026, 11, 19)], 7, 400, 0)
    fitted = fit(sample, 0, kinds=("free",), rounds=30)
    grid = frame_with(list(range(-400, 700, 10)))

    out = running_max(fitted, grid, "free", 5)

    assert np.all(np.diff(out) >= 0)
    assert features(grid, 5)["forecast_slack"].is_sorted()


def test_main_reports_both_versions(tmp_path, capsys):
    write_days(tmp_path, date(2026, 11, 11), date(2026, 11, 20))

    main(
        [
            "2026-11-18",
            "2026-11-19",
            "2026-11-20",
            "2026-11-20",
            "--train-rows",
            "300",
            "--probe-rows",
            "100",
            "--data",
            str(tmp_path),
        ]
    )
    out = capsys.readouterr().out

    assert "Reliability, floored at 20 minutes" in out
    assert "Change when forecast slack grows" in out
