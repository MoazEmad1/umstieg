from datetime import date

import numpy as np
from test_model import row, scored_frame, write_days

from umstieg.constraints import main, repaired
from umstieg.model import CONSTRAINED, INCREASING, NUMERIC, boosting, features


class Step:
    def predict_proba(self, x):
        slack = x[:, 0]
        p = np.where(slack < 0, 0.2, np.where(slack < 60, 0.6, 0.5))
        return np.column_stack([1 - p, p])


class Plain:
    def matrix(self, frame):
        return frame.select(NUMERIC).to_numpy().astype(float)


def test_each_version_drops_one_constraint():
    assert CONSTRAINED["boosting"] == INCREASING
    assert CONSTRAINED["free"] == frozenset()
    assert CONSTRAINED["no_forecast_slack"] == {"slack", "history"}
    assert CONSTRAINED["no_slack"] == {"forecast_slack", "history"}
    assert CONSTRAINED["no_history"] == {"forecast_slack", "slack"}
    params = boosting(0, CONSTRAINED["no_slack"]).get_params()
    assert params["monotonic_cst"][:3] == [1, 0, 0]


def test_repair_removes_a_drop_and_never_lowers():
    fitted = {"encoder": Plain(), "models": {("free", 5): Step()}}
    gaps = [150, 200, 230, 300]
    frame = scored_frame([row(True, g) for g in gaps])

    plain = Step().predict_proba(Plain().matrix(features(frame, 5)))[:, 1]
    fixed = repaired(fitted, frame, "free", 5)

    assert list(plain) == [0.2, 0.6, 0.6, 0.5]
    assert list(fixed) == [0.2, 0.6, 0.6, 0.6]
    assert np.all(fixed >= plain)
    assert np.all(np.diff(fixed) >= 0)


def test_main_reports_every_version(tmp_path, capsys):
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

    assert "Rounds for no_history at 5, 10 and 20 minutes" in out
    assert "Free model, change when forecast slack grows" in out
    assert "Reliability, repaired on probe rows at 20 minutes" in out
