from datetime import date

import numpy as np
import polars as pl
from test_modes import with_modes
from test_walk import write_days

from umstieg.hold import RULES, alert_moment, chosen, counts, disagreed, main


def flags(*values):
    return np.array(values, dtype=bool)


W = {
    20: flags(1, 1, 0, 0, 1, 0),
    10: flags(1, 0, 1, 0, 1, 0),
    5: flags(1, 0, 1, 1, 0, 0),
    "sure": flags(0, 1, 0, 0, 0, 0),
}


def test_each_rule_picks_its_moment():
    assert alert_moment(W, "last only").tolist() == [5, 0, 5, 5, 0, 0]
    assert alert_moment(W, "first").tolist() == [20, 20, 10, 5, 20, 0]
    assert alert_moment(W, "two in a row").tolist() == [10, 0, 5, 5, 10, 0]
    assert alert_moment(W, "two in a row, early if sure").tolist() == [10, 20, 5, 5, 10, 0]


def test_a_warning_only_at_twenty_minutes_alerts_only_under_first_or_sure():
    w = {20: flags(1), 10: flags(0), 5: flags(0), "sure": flags(0)}
    assert [int(alert_moment(w, r)[0]) for r in RULES] == [0, 20, 0, 0]
    w["sure"] = flags(1)
    assert int(alert_moment(w, "two in a row, early if sure")[0]) == 20


def test_an_alert_disagrees_when_any_later_moment_does_not_warn():
    at = alert_moment(W, "first")
    assert disagreed(W, at).tolist() == [False, True, False, False, True, False]
    assert not disagreed(W, alert_moment(W, "last only")).any()


def test_counts_split_alerts_and_take_minutes_from_the_alert_moment():
    rows = pl.DataFrame(
        {
            "held": [False, True, False, False, True, False],
            "lead_20": [1200.0] * 6,
            "lead_10": [600.0] * 6,
            "lead_5": [300.0] * 6,
        }
    )

    c = counts(rows, W, "two in a row")

    assert c["alerts"] == 4
    assert c["needless"] == 1
    assert c["missed"] == 4
    assert c["missed_unalerted"] == 1
    assert c["warning_seconds"] == 600 + 300 + 300
    assert (c["at_20"], c["at_10"], c["at_5"]) == (0, 2, 2)


def test_the_chosen_rule_has_most_minutes_within_five_percent_of_the_cheapest():
    totals = pl.DataFrame(
        {
            "method": ["model"] * 4 + ["buffered"],
            "rule": [*RULES, "first"],
            "cost_per_1000": [100.0, 120.0, 104.0, 106.0, 50.0],
            "minutes_per_miss": [5.0, 9.0, 7.0, 8.0, 20.0],
        }
    )

    assert chosen(totals) == "two in a row"


def test_main_scores_every_rule_on_the_same_rows(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    write_days(data, date(2026, 11, 7), date(2026, 11, 26))
    with_modes(data)
    out_table = tmp_path / "out" / "days.csv"

    main(
        [
            "2026-11-18",
            "2026-11-24",
            "2026-11-14..2026-11-15",
            "2026-11-25",
            "--train-rows",
            "600",
            "--draws",
            "50",
            "--data",
            str(data),
            "--days-table",
            str(out_table),
        ]
    )
    out = capsys.readouterr().out
    written = pl.read_csv(out_table)

    all_rows = written.filter(pl.col("subset") == "all")
    assert all_rows.height == 3 * 2 * len(RULES)
    assert all_rows.group_by("day").agg(pl.col("rows").n_unique())["rows"].to_list() == [1] * 3
    assert (written["alerts"] == written["at_20"] + written["at_10"] + written["at_5"]).all()
    assert (written["missed_unalerted"] <= written["missed"]).all()
    assert (written["needless"] <= written["alerts"]).all()
    assert "Chosen rule" in out
    assert "model minus buffered feed, all rows" in out
