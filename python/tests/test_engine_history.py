import shutil
from datetime import date, timedelta

import pytest
from test_transfers_build import DAY, seed
from test_walk import write_days

from umstieg.engine.history import build, missing
from umstieg.engine.run import Engine


def test_missing_lists_the_days_before_until_that_are_not_built(tmp_path):
    (tmp_path / "2026-11-24.parquet").touch()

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


@pytest.fixture
def days(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    write_days(source, date(2026, 11, 17), date(2026, 11, 24))
    return source, tmp_path / "live"


def test_the_engine_picks_up_a_day_built_after_it_started(days):
    source, live = days
    live.mkdir()
    engine = Engine(None, {"facts": {"commit": "x"}}, live)
    day = date(2026, 11, 25)

    assert engine.tables(day)["base_rate"] is None
    shutil.copy(source / "2026-11-24.parquet", live / "2026-11-24.parquet")
    assert engine.tables(day)["base_rate"] is not None
