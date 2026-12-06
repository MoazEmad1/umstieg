from datetime import date, timedelta

import polars as pl
import pytest

from umstieg.baselines import (
    brier,
    caught,
    day_type,
    false_comfort,
    main,
    predict_day,
    reliability,
)

TEST_DAY = date(2026, 11, 25)


def row(day, connection, held, a_mode="Bus", b_mode="Tram", slack=150, gap=200):
    a_route, b_route = connection
    return {
        "day": day,
        "day_type": day_type(day),
        "a_route_id": a_route,
        "from_stop_id": "X",
        "b_route_id": b_route,
        "b_last_stop_id": "T",
        "to_stop_id": "Y",
        "a_mode": a_mode,
        "b_mode": b_mode,
        "slack": slack,
        "min_transfer_time": 180,
        "held": held,
        "forecast_gap_5": gap,
        "forecast_gap_10": gap,
        "forecast_gap_20": gap,
    }


def frame(rows):
    return pl.DataFrame(rows, schema_overrides={"a_mode": pl.String, "b_mode": pl.String})


def history_rows():
    weekdays = [date(2026, 11, d) for d in (18, 19, 20, 23, 24)]
    saturday, sunday = date(2026, 11, 21), date(2026, 11, 22)
    rows = []
    for i in range(20):
        rows.append(row(weekdays[i % 5], ("A1", "B1"), held=i < 15))
    for i in range(10):
        rows.append(row(weekdays[i % 5], ("A2", "B2"), held=True))
        rows.append(row(saturday, ("A2", "B2"), held=False))
    rows.append(row(sunday, ("A9", "B9"), held=False, slack=400))
    rows.append(row(TEST_DAY - timedelta(days=8), ("A1", "B1"), held=False))
    return rows


def test_day_types():
    assert day_type(date(2026, 11, 25)) == "weekday"
    assert day_type(date(2026, 11, 29)) == "sunday"
    assert day_type(date(2026, 11, 28)) == "saturday"


def test_history_falls_back_level_by_level():
    test = [
        row(TEST_DAY, ("A1", "B1"), held=True),
        row(TEST_DAY, ("A2", "B2"), held=True),
        row(TEST_DAY, ("A3", "B3"), held=True),
        row(TEST_DAY, ("A4", "B4"), held=True, a_mode=None, b_mode=None),
    ]
    out = predict_day(frame(history_rows() + test), TEST_DAY, history_days=7)
    by_route = {r["a_route_id"]: r for r in out.iter_rows(named=True)}

    assert by_route["A1"]["history_level"] == "connection, same kind of day"
    assert by_route["A1"]["history"] == pytest.approx(0.75)
    assert by_route["A1"]["history_n"] == 20

    assert by_route["A2"]["history_level"] == "connection, any day"
    assert by_route["A2"]["history"] == pytest.approx(0.5)
    assert by_route["A2"]["history_n"] == 20

    assert by_route["A3"]["history_level"] == "modes and slack"
    assert by_route["A3"]["history"] == pytest.approx(25 / 40)
    assert by_route["A3"]["history_n"] == 40

    weekday_rows = 20 + 10
    weekday_held = 15 + 10
    assert by_route["A4"]["history_level"] == "base rate"
    assert by_route["A4"]["history"] == pytest.approx(weekday_held / weekday_rows)
    assert by_route["A4"]["base_rate"] == pytest.approx(weekday_held / weekday_rows)
    assert by_route["A4"]["history_n"] == 0


def test_history_never_uses_the_test_day():
    rows = history_rows() + [row(TEST_DAY, ("A1", "B1"), held=True) for _ in range(30)]
    out = predict_day(frame(rows), TEST_DAY, history_days=7)

    assert out.height == 30
    assert out["history"].to_list() == [pytest.approx(0.75)] * 30


def test_feed_says_held_when_forecast_gap_covers_the_walk():
    test = [
        row(TEST_DAY, ("A1", "B1"), held=True, gap=180),
        row(TEST_DAY, ("A1", "B1"), held=True, gap=179),
    ]
    out = predict_day(frame(history_rows() + test), TEST_DAY, history_days=7)

    assert sorted(out["feed_5"].to_list()) == [0.0, 1.0]


def test_measures():
    df = pl.DataFrame(
        {
            "p": [1.0, 1.0, 0.0, 0.0, 0.8],
            "held": [True, False, False, True, True],
        }
    )

    assert brier(df, "p") == pytest.approx((0 + 1 + 0 + 1 + 0.04) / 5)
    assert caught(df, "p") == pytest.approx(1 / 2)
    assert false_comfort(df, "p") == pytest.approx(1 / 3)


def test_reliability_groups_by_tenths():
    df = pl.DataFrame({"p": [0.05, 0.15, 0.19, 1.0], "held": [False, True, False, True]})

    out = reliability(df, "p")

    assert out["group"].to_list() == pytest.approx([0.0, 0.1, 0.9])
    assert out["rows"].to_list() == [1, 2, 1]
    assert out["held"].to_list() == pytest.approx([0.0, 0.5, 1.0])


def test_main_writes_a_report_from_parquet_files(tmp_path, capsys):
    rows = frame(history_rows() + [row(TEST_DAY, ("A1", "B1"), held=False, gap=100)])
    for (day,), part in rows.group_by("day"):
        part.drop("day", "day_type").write_parquet(tmp_path / f"{day.isoformat()}.parquet")
    for offset in range(1, 8):
        day = TEST_DAY - timedelta(days=offset)
        if not (tmp_path / f"{day.isoformat()}.parquet").exists():
            rows.head(0).drop("day", "day_type").write_parquet(
                tmp_path / f"{day.isoformat()}.parquet"
            )

    main(["2026-11-25", "2026-11-25", "--data", str(tmp_path)])
    out = capsys.readouterr().out

    assert "Test days 2026-11-25 to 2026-11-25" in out
    assert "History reliability" in out
    assert "connection, same kind of day" in out
