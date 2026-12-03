from datetime import UTC, date, datetime

import polars as pl

from umstieg.transfers import berlin_holidays, easter_sunday, manifest


def test_easter_sunday():
    assert easter_sunday(2025) == date(2025, 4, 20)
    assert easter_sunday(2026) == date(2026, 4, 5)
    assert easter_sunday(2027) == date(2027, 3, 28)


def test_berlin_holidays_2026():
    assert berlin_holidays(2026) == {
        date(2026, 1, 1),
        date(2026, 3, 8),
        date(2026, 4, 3),
        date(2026, 4, 6),
        date(2026, 5, 1),
        date(2026, 5, 14),
        date(2026, 5, 25),
        date(2026, 10, 3),
        date(2026, 12, 25),
        date(2026, 12, 26),
    }


def test_manifest_counts_rows_and_held():
    df = pl.DataFrame({"held": [True, False, True]})

    meta = manifest(date(2026, 11, 25), df, {"arrivals": 7}, "abc")

    assert meta["day"] == "2026-11-25"
    assert meta["rows"] == 3
    assert meta["held"] == 2
    assert meta["git_commit"] == "abc"
    assert meta["stats"] == {"arrivals": 7}
    assert len(meta["sql_sha256"]) == 64
    assert datetime.fromisoformat(meta["built_at"]).tzinfo == UTC
