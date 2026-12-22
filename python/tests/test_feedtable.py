from datetime import date

import polars as pl
import pytest
from test_modes import with_modes
from test_walk import write_days

from umstieg import feedtable
from umstieg.baselines import HORIZONS
from umstieg.live import live_view

DAYS = [date(2026, 11, d) for d in (18, 19, 20)]


@pytest.fixture
def data(tmp_path):
    write_days(tmp_path, DAYS[0], DAYS[-1])
    with_modes(tmp_path)
    return tmp_path


def live(data, day, h):
    frame = feedtable.read_day(data, day)
    return live_view(frame.filter(pl.col(f"live_ok_{h}")))


def test_a_cell_predicts_the_share_that_held_in_training(data, monkeypatch):
    monkeypatch.setattr(feedtable, "MIN_ROWS", 1)
    tables = feedtable.fit(data, DAYS)

    for h in HORIZONS:
        for walk in feedtable.WALKS:
            view = pl.concat([feedtable.view_at(live(data, d, h), "all", walk) for d in DAYS])
            scored = feedtable.cells(view, h).with_columns(
                p=pl.Series(feedtable.predict(tables, view, walk, h))
            )
            per_cell = scored.group_by(feedtable.CELL).agg(
                share=pl.col("held").mean(), p=pl.col("p").first(), kinds=pl.col("p").n_unique()
            )
            assert (per_cell["kinds"] == 1).all()
            assert per_cell["p"].to_list() == pytest.approx(per_cell["share"].to_list())


def test_a_small_cell_falls_back_to_all_modes(data, monkeypatch):
    monkeypatch.setattr(feedtable, "MIN_ROWS", 10**9)
    tables = feedtable.fit(data, DAYS)
    view = pl.concat([feedtable.view_at(live(data, d, 5), "all", "listed") for d in DAYS])

    scored = feedtable.cells(view, 5).with_columns(
        p=pl.Series(feedtable.predict(tables, view, "listed", 5))
    )

    per_spare = scored.group_by("spare").agg(
        share=pl.col("held").mean(), p=pl.col("p").first(), kinds=pl.col("p").n_unique()
    )
    assert (per_spare["kinds"] == 1).all()
    assert per_spare["p"].to_list() == pytest.approx(per_spare["share"].to_list())


def test_a_spare_time_never_seen_gives_the_feeds_yes_or_no(data):
    tables = feedtable.fit(data, DAYS)
    fine, coarse = tables[("listed", 5)]
    tables[("listed", 5)] = (fine.clear(), coarse.clear())
    view = feedtable.view_at(live(data, DAYS[0], 5), "all", "listed")

    assert feedtable.predict(tables, view, "listed", 5).tolist() == view["feed_5"].to_list()


def losses(table_rows=10.0):
    rows = []
    for day, (feed, tab, model) in {"a": (5.0, 3.0, 2.0), "b": (5.0, 4.0, 4.5)}.items():
        for method, loss, n in (
            ("feed", feed, 10.0),
            ("feed table", tab, table_rows),
            ("model", model, 10.0),
        ):
            rows.append(
                {
                    "method": method,
                    "day": day,
                    "rows": n,
                    "measure": "Brier score",
                    "what": "all",
                    "minutes": 5,
                    "loss": loss,
                }
            )
    return pl.DataFrame(rows)


def test_the_gain_is_measured_against_the_table():
    out = feedtable.compare(losses(), 200, 0)[0]

    assert out["gain_vs_feed"] == pytest.approx(0.35)
    assert out["gain_vs_table"] == pytest.approx(0.5 / 7)
    assert out["table_minus_model"] == pytest.approx(0.025)
    assert out["low"] == pytest.approx(-0.05)
    assert out["high"] == pytest.approx(0.1)
    assert out["days_model_lower"] == 1


def test_refuses_to_compare_different_rows():
    with pytest.raises(ValueError, match="same rows"):
        feedtable.compare(losses(table_rows=9.0), 200, 0)
