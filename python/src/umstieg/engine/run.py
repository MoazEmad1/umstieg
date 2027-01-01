import argparse
import json
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl

from umstieg.baselines import HORIZONS
from umstieg.engine import model as engine_model
from umstieg.engine.counts import history_for, present_days
from umstieg.engine.live import cancelled, due, frame, link, read_inputs, score, view
from umstieg.hold import CHOSEN
from umstieg.model import features
from umstieg.walk import EXTRA

WARN = 0.75
SURE = 0.5
SETTLE = timedelta(minutes=60)
OPEN = timedelta(minutes=60)
ORDER = tuple(sorted(HORIZONS, reverse=True))


def decide(p: dict[int, float]) -> tuple[int, str] | None:
    if p.get(20, 1.0) < SURE:
        return 20, "sure at 20"
    if p.get(20, 1.0) < WARN and p.get(10, 1.0) < WARN:
        return 10, "two in a row"
    if p.get(5, 1.0) < WARN:
        return 5, "at 5"
    return None


def decided_at(p: dict[int, float], minutes: int) -> tuple[int, str] | None:
    seen = {h: v for h, v in p.items() if h >= minutes}
    out = decide(seen)
    return out if out and out[0] == minutes else None


class Engine:
    def __init__(
        self,
        conn,
        saved: dict,
        data_dir: Path,
        history_days: int = 7,
        scorer: Callable = score,
    ):
        self.conn = conn
        self.saved = saved
        self.commit = saved["facts"]["commit"]
        self.data_dir = data_dir
        self.history_days = history_days
        self.scorer = scorer
        self.history: dict[tuple, dict] = {}

    def tables(self, day: date) -> dict:
        key = (day, tuple(present_days(self.data_dir, day, self.history_days)))
        if key not in self.history:
            self.history = {
                k: v
                for k, v in self.history.items()
                if k[0] != day and k[0] >= day - timedelta(days=1)
            }
            self.history[key] = history_for(self.data_dir, day, self.history_days)
        return self.history[key]

    def next_snapshots(self, limit: int = 100) -> list[tuple[str, datetime]]:
        return self.conn.execute(
            "WITH s AS ("
            "  SELECT s.snapshot_id, s.fetched_at, s.trip_updates > 0 AS has_feed,"
            "         coalesce(w.trip_updates, 0) >= s.trip_updates AS written"
            "  FROM rt_snapshot s"
            "  LEFT JOIN rt_snapshot_written w ON w.snapshot_id = s.snapshot_id"
            "  LEFT JOIN engine.progress p ON p.source = s.source"
            "  WHERE s.source = 'production'"
            "    AND (p.source IS NULL"
            "         OR (s.fetched_at, s.snapshot_id) > (p.fetched_at, p.snapshot_id))"
            "), last_written AS ("
            "  SELECT max(fetched_at) AS t FROM s WHERE has_feed AND written"
            "), blocked AS ("
            "  SELECT min(s.fetched_at) AS t FROM s, last_written l"
            "  WHERE s.has_feed AND s.fetched_at > coalesce(l.t, '-infinity')"
            ")"
            " SELECT s.snapshot_id, s.fetched_at FROM s, blocked b"
            " WHERE s.fetched_at < coalesce(b.t, 'infinity')"
            " ORDER BY s.fetched_at, s.snapshot_id LIMIT %s",
            (limit,),
        ).fetchall()

    def process(self, snapshot_id: str, fetched_at: datetime) -> dict[str, int]:
        scored_from = dict(
            self.conn.execute(
                "SELECT watch_id, scored_from FROM engine.watch WHERE done_at IS NULL"
                " AND a_arr_plan <= %s ORDER BY watch_id",
                (fetched_at + OPEN,),
            ).fetchall()
        )
        open_ids = list(scored_from)
        counts = {"scores": 0, "alerts": 0, "settled": 0}
        if open_ids:
            link(self.conn, open_ids)
            scored_from |= self.start([w for w, first in scored_from.items() if first is None])
            inputs = read_inputs(self.conn, open_ids, fetched_at)
            p = self.scored(open_ids)
            alerted = {
                r[0]
                for r in self.conn.execute(
                    "SELECT watch_id FROM engine.alert WHERE watch_id = ANY(%s)", (open_ids,)
                ).fetchall()
            }
            gone = cancelled(inputs, fetched_at)
            for w, rule in gone.items():
                self.conn.execute(
                    "UPDATE engine.watch SET cancelled_at = %s WHERE watch_id = %s", (fetched_at, w)
                )
                if w not in alerted:
                    self.alert(w, (None, rule), None, snapshot_id, fetched_at)
                    alerted.add(w)
                    counts["alerts"] += 1
            running = inputs.filter(
                pl.col("cancelled_at").is_null() & ~pl.col("watch_id").is_in(list(gone))
            )
            skip = {(w, h) for w in open_ids for h in HORIZONS if h in p[w] or h > scored_from[w]}
            todo = due(running, fetched_at, skip)
            rows = frame(inputs)
            for h in ORDER:
                ids = [w for w, m in todo if m == h]
                if not ids:
                    continue
                counts["scores"] += self.score_moment(rows, ids, h, snapshot_id, fetched_at, p)
                for w in ids:
                    if w in alerted:
                        continue
                    decision = decided_at(p[w], h)
                    if decision:
                        self.alert(w, decision, p[w][h], snapshot_id, fetched_at)
                        alerted.add(w)
                        counts["alerts"] += 1
            counts["settled"] = self.settle(inputs, fetched_at)
        self.conn.execute(
            "INSERT INTO engine.progress (source, snapshot_id, fetched_at)"
            " VALUES ('production', %s, %s)"
            " ON CONFLICT (source) DO UPDATE SET snapshot_id = EXCLUDED.snapshot_id,"
            " fetched_at = EXCLUDED.fetched_at, updated_at = now()",
            (snapshot_id, fetched_at),
        )
        self.conn.execute(
            "INSERT INTO engine.processed (snapshot_id, fetched_at, finished_at)"
            " VALUES (%s, %s, clock_timestamp())",
            (snapshot_id, fetched_at),
        )
        return counts

    def start(self, ids: list[int]) -> dict[int, int]:
        out = dict.fromkeys(ids, max(HORIZONS))
        last = self.conn.execute(
            "SELECT fetched_at FROM engine.progress WHERE source = 'production'"
        ).fetchone()
        if ids and last:
            passed = set(due(read_inputs(self.conn, ids, last[0]), last[0], set()))
            out = {w: max((h for h in HORIZONS if (w, h) not in passed), default=0) for w in ids}
        for w, first in out.items():
            self.conn.execute(
                "UPDATE engine.watch SET scored_from = %s WHERE watch_id = %s", (first, w)
            )
        return out

    def scored(self, ids: list[int]) -> dict[int, dict[int, float]]:
        out: dict[int, dict[int, float]] = {w: {} for w in ids}
        for w, minutes, p in self.conn.execute(
            "SELECT watch_id, minutes, p FROM engine.score WHERE watch_id = ANY(%s)", (ids,)
        ).fetchall():
            out[w][minutes] = p
        return out

    def score_moment(self, rows, ids, h, snapshot_id, fetched_at, p) -> int:
        picked = rows.filter(pl.col("watch_id").is_in(ids))
        n = 0
        for day in picked["day"].unique().to_list():
            part = view(picked.filter(pl.col("day") == day), self.tables(day))
            probs = self.scorer(self.saved, part, h)
            used = features(part, h, EXTRA)
            for w, prob, inputs in zip(
                part["watch_id"], probs, used.iter_rows(named=True), strict=True
            ):
                self.conn.execute(
                    "INSERT INTO engine.score (watch_id, minutes, snapshot_id, fetched_at, p,"
                    " inputs, model_commit) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (w, h, snapshot_id, fetched_at, float(prob), json.dumps(inputs), self.commit),
                )
                p[w][h] = float(prob)
                n += 1
        return n

    def alert(self, w, decision, prob, snapshot_id, fetched_at) -> None:
        minutes, rule = decision
        self.conn.execute(
            "INSERT INTO engine.alert (watch_id, minutes, rule, p, snapshot_id, fetched_at)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            (w, minutes, rule, prob, snapshot_id, fetched_at),
        )
        payload = {"watch_id": w, "minutes": minutes, "rule": rule, "p": prob}
        self.conn.execute(
            "INSERT INTO engine.outbox (watch_id, payload) VALUES (%s, %s)",
            (w, json.dumps(payload)),
        )

    def settle(self, inputs: pl.DataFrame, fetched_at: datetime) -> int:
        ends = inputs.select(
            "watch_id",
            pl.max_horizontal(
                pl.col("a_fc").fill_null(pl.col("a_arr_plan")),
                pl.col("b_fc").fill_null(pl.col("b_dep_plan")),
            ).alias("end"),
        )
        ids = [w for w, end in ends.iter_rows() if end is not None and end + SETTLE <= fetched_at]
        if not ids:
            return 0
        rows = {r["watch_id"]: r for r in inputs.iter_rows(named=True)}
        for w in ids:
            listed, a_off, b_off = (rows[w][c] for c in ("min_transfer_time", "a_off", "b_off"))
            self.conn.execute(
                "INSERT INTO engine.outcome (watch_id, a_arr, b_dep, a_off, b_off, held)"
                " SELECT w.watch_id, t.a_arr, t.b_dep, o.a_off, o.b_off,"
                "        CASE WHEN o.a_off IS NULL AND o.b_off IS NULL"
                "             THEN t.b_dep - t.a_arr"
                "                  >= make_interval(secs => coalesce(w.walk_seconds, %s))"
                "             WHEN w.cancelled_at IS NOT NULL THEN false END"
                " FROM engine.watch w"
                " LEFT JOIN rt_stop_time_latest a ON a.source = 'production'"
                "  AND a.trip_id = w.a_trip_id AND a.service_date = w.a_service_date"
                "  AND a.stop_key_from_id = w.a_stop_key_from_id AND a.stop_key = w.a_stop_key"
                " LEFT JOIN rt_stop_time_latest b ON b.source = 'production'"
                "  AND b.trip_id = w.b_trip_id AND b.service_date = w.b_service_date"
                "  AND b.stop_key_from_id = w.b_stop_key_from_id AND b.stop_key = w.b_stop_key"
                " CROSS JOIN (SELECT %s::text AS a_off, %s::text AS b_off) o"
                " CROSS JOIN LATERAL (SELECT"
                "   CASE WHEN a.arrival_delay IS NOT NULL AND o.a_off IS NULL"
                "        THEN a.arrival_time END AS a_arr,"
                "   CASE WHEN b.departure_delay IS NOT NULL AND o.b_off IS NULL"
                "        THEN b.departure_time END AS b_dep) t"
                " WHERE w.watch_id = %s",
                (listed or 180, a_off, b_off, w),
            )
            self.conn.execute(
                "UPDATE engine.watch SET done_at = %s WHERE watch_id = %s", (fetched_at, w)
            )
        return len(ids)

    def run_once(self) -> int:
        done = 0
        while batch := self.next_snapshots():
            for snapshot_id, fetched_at in batch:
                self.process(snapshot_id, fetched_at)
                self.conn.commit()
                done += 1
        return done


def main(argv: list[str] | None = None) -> None:
    from umstieg.db import connect

    parser = argparse.ArgumentParser(description=f"Score watched connections ({CHOSEN}).")
    parser.add_argument("--model", type=Path, default=Path("../data/engine"))
    parser.add_argument("--data", type=Path, default=Path("../data/datasets/live"))
    parser.add_argument("--interval", type=float, default=10.0)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args(argv)

    saved = engine_model.load(args.model)
    with connect() as conn:
        engine = Engine(conn, saved, args.data)
        while True:
            done = engine.run_once()
            if done:
                print(f"processed {done} snapshots", flush=True)
            if args.once:
                break
            if not done:
                time.sleep(args.interval)


if __name__ == "__main__":
    main()
