from datetime import date

import numpy as np
import pytest
from test_model import write_days

from umstieg.calibration import calibrator, main


def test_calibrator_maps_to_the_share_held():
    p = np.array([0.2] * 10 + [0.6] * 10)
    held = np.array([1.0] * 5 + [0.0] * 5 + [1.0] * 9 + [0.0])

    out = calibrator(p, held).predict(np.array([0.2, 0.6]))

    assert out == pytest.approx([0.5, 0.9])


def test_calibrator_keeps_the_order():
    rng = np.random.default_rng(3)
    p = rng.random(2000)
    held = (rng.random(2000) < np.sqrt(p)).astype(float)

    out = calibrator(p, held).predict(np.linspace(-0.5, 1.5, 201))

    assert np.all(np.diff(out) >= 0)
    assert out.min() >= 0 and out.max() <= 1


def test_main_refuses_days_out_of_order(tmp_path):
    with pytest.raises(SystemExit):
        main(["2026-11-18", "2026-11-24", "2026-11-24", "2026-12-01", "--data", str(tmp_path)])


def test_main_uses_each_day_for_one_job(tmp_path, capsys):
    write_days(tmp_path, date(2026, 11, 11), date(2026, 11, 27))

    main(
        [
            "2026-11-18",
            "2026-11-22",
            "2026-11-24",
            "2026-11-27",
            "--train-rows",
            "500",
            "--data",
            str(tmp_path),
        ]
    )
    out = capsys.readouterr().out

    assert "Calibration days 2026-11-23 to 2026-11-24" in out
    assert "Calibration days: 400 rows" in out
    assert "All test rows: 600" in out
    assert "Reference model trained on 2026-11-18 to 2026-11-24" in out
    assert "Reliability on the test days, calibrated at 20 minutes" in out
