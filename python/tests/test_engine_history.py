import shutil
from datetime import date, timedelta

import polars as pl
import pytest
from polars.testing import assert_frame_equal
from test_transfers_build import DAY, seed
from test_walk import write_days

from umstieg.baselines import history_tables, load
from umstieg.engine.counts import COLUMNS, history_for, write_counts
from umstieg.engine.history import build, missing
from umstieg.engine.run import Engine


def test_missing_lists_the_days_before_until_that_are_not_counted(tmp_path):
    (tmp_path / "2026-11-25.parquet").touch()
    (tmp_path / "counts").mkdir()
    for name in ("connection", "slack"):
        (tmp_path / "counts" / f"2026-11-24.{name}.parquet").touch()

    assert missing(tmp_path, date(2026, 11, 26), 3) == [date(2026, 11, 23), date(2026, 11, 25)]


def test_builds_only_what_is_missing_and_skips_days_without_data(db, tmp_path, monkeypatch):
    monkeypatch.setenv("UMSTIEG_COMMIT", "test")
    seed(db)
    db.commit()

    first = build(db, tmp_path, DAY + timedelta(days=1), 2)
    second = build(db, tmp_path, DAY + timedelta(days=1), 2)

    assert first[DAY].endswith("rows")
    assert first[DAY - timedelta(days=1)].startswith("skipped")
    assert list(second) == [DAY - timedelta(days=1)]
    assert (tmp_path / f"{DAY.isoformat()}.json").read_text().count('"git_commit": "test"') == 1

    shutil.rmtree(tmp_path / "counts")
    assert build(db, tmp_path, DAY + timedelta(days=1), 1) == {DAY: "counted"}
    assert (tmp_path / "counts" / f"{DAY.isoformat()}.slack.parquet").exists()


@pytest.fixture
def days(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    write_days(source, date(2026, 11, 17), date(2026, 11, 24))
    return source, tmp_path / "live"


def count(source, live, *days):
    for day in days:
        write_counts(live, day, pl.read_parquet(source / f"{day}.parquet", columns=COLUMNS))


@pytest.mark.parametrize("day", [date(2026, 11, 21), date(2026, 11, 22), date(2026, 11, 25)])
def test_counts_give_the_same_history_as_the_rows(days, day):
    source, live = days
    built = [date(2026, 11, d) for d in range(17, 25)]
    count(source, live, *built)
    window = [d for d in built if day - timedelta(days=7) <= d < day]

    want = history_tables(load(source, window, COLUMNS), day)
    got = history_for(live, day, 7)

    for name in ("kind", "any", "slack"):
        keys = want[name].columns[:-2]
        assert_frame_equal(
            got[name], want[name], check_row_order=False, check_dtypes=False, check_exact=True
        )
        assert got[name].columns[:-2] == keys
    assert got["base_rate"] == want["base_rate"]


def test_history_leaves_out_days_that_are_not_counted(days):
    source, live = days
    assert history_for(live, date(2026, 11, 25), 7)["base_rate"] is None

    count(source, live, date(2026, 11, 23))
    want = history_tables(load(source, [date(2026, 11, 23)], COLUMNS), date(2026, 11, 25))
    assert history_for(live, date(2026, 11, 25), 7)["base_rate"] == want["base_rate"]


def test_the_engine_picks_up_a_day_built_after_it_started(days):
    source, live = days
    live.mkdir()
    engine = Engine(None, {"facts": {"commit": "x"}}, live)
    day = date(2026, 11, 25)

    assert engine.tables(day)["base_rate"] is None
    count(source, live, date(2026, 11, 24))
    assert engine.tables(day)["base_rate"] is not None
    assert len(engine.history) == 1
