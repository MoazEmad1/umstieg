from datetime import date

import polars as pl
import pytest
from test_model import write_days

from umstieg.model import split_day
from umstieg.unseen import gap, main, without


def test_split_day_covers_every_row_once():
    frame = pl.DataFrame({"x": list(range(1000))})

    sampled, rest = split_day(frame, 0.3, seed=4)

    assert sampled.height + rest.height == 1000
    assert set(sampled["x"]).isdisjoint(rest["x"])
    assert sampled.equals(frame.sample(fraction=0.3, seed=4))


def test_without_leaves_out_only_that_day():
    days = [date(2026, 11, 18), date(2026, 11, 19), date(2026, 11, 20)]

    assert without(days, date(2026, 11, 19)) == [date(2026, 11, 18), date(2026, 11, 20)]


def test_gap_is_share_held_minus_prediction():
    frame = pl.DataFrame(
        {"p": [0.42, 0.44, 0.46, 0.48, 0.9], "held": [True, True, False, False, True]}
    )

    out = gap(frame, "p")

    assert out["rows"] == 4
    assert out["gap"] == pytest.approx(0.5 - 0.45)


def test_main_scores_three_groups(tmp_path, capsys):
    write_days(tmp_path, date(2026, 11, 11), date(2026, 11, 20))

    main(["2026-11-18", "2026-11-20", "--train-rows", "300", "--data", str(tmp_path)])
    out = capsys.readouterr().out

    assert "Model without 2026-11-19" in out
    assert "Reliability, left out rows at 20 minutes" in out
    assert "The 0.4 group per left-out day" in out
    for name in ("sampled", "unsampled", "left out"):
        assert name in out
