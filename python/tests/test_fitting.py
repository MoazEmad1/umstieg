from datetime import date

from test_model import write_days

from umstieg.fitting import main
from umstieg.model import CATEGORICAL, INCREASING, NUMERIC, boosting


def test_default_boosting_is_unchanged():
    params = boosting(0).get_params()

    assert params["monotonic_cst"] == [1 if c in INCREASING else 0 for c in NUMERIC + CATEGORICAL]
    assert params["early_stopping"] is True
    assert params["max_iter"] == 3000


def test_free_boosting_has_no_constraints():
    params = boosting(0, monotonic=False).get_params()

    assert params["monotonic_cst"] is None
    assert params["early_stopping"] is True


def test_long_boosting_runs_every_round(tmp_path, capsys):
    write_days(tmp_path, date(2026, 11, 11), date(2026, 11, 20))

    main(
        [
            "2026-11-18",
            "2026-11-19",
            "2026-11-20",
            "2026-11-20",
            "--train-rows",
            "300",
            "--rounds",
            "40",
            "--data",
            str(tmp_path),
        ]
    )
    out = capsys.readouterr().out

    assert "Rounds for long at 5, 10 and 20 minutes: 40, 40, 40" in out
    assert "Reliability, free on unsampled rows at 20 minutes" in out
    assert "Reliability, long on test rows at 5 minutes" in out
