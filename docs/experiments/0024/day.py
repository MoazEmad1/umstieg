import argparse
import gzip
import http.client
import itertools
import json
import os
import random
import shutil
import socket
import subprocess
import tarfile
import threading
import time
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl
import psycopg

from umstieg.db import conninfo
from umstieg.engine.counts import COLUMNS, write_counts
from umstieg.transfers import git_commit

ROOT = Path(__file__).parents[3]
DATA = ROOT / "data/0024"
PROJECT = "umstieg-0024"
FILES = ("compose.yaml", "deploy/compose.yaml", "docs/experiments/0024/compose.yaml")
PROFILES = ("live", "sink", "engine", "history", "gtfs-load")
INTERRUPTED = ("engine", "rt-sink", "follow", "kafka", "postgres")
FAST = {"FOLLOW_INTERVAL": "1s", "ENGINE_INTERVAL": "1"}
REAL = {"FOLLOW_INTERVAL": "5s", "ENGINE_INTERVAL": "10"}
WAIT_LIMIT = 900
SOCKET = os.environ.get("DOCKER_SOCKET", str(Path.home() / ".docker/run/docker.sock"))


def compose(*args: str, env: dict | None = None, **kwargs) -> subprocess.CompletedProcess:
    command = ["docker", "compose", "-p", PROJECT]
    for f in FILES:
        command += ["-f", f]
    for p in PROFILES:
        command += ["--profile", p]
    return subprocess.run(
        command + list(args), cwd=ROOT, env={**os.environ, **(env or {})}, check=True, **kwargs
    )


def docker(*args: str) -> None:
    subprocess.run(["docker", *args], check=True, stdout=subprocess.DEVNULL)


def moment(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


def fetched_at(meta: dict) -> datetime:
    seconds, _, fraction = meta["fetchedAt"].removesuffix("Z").partition(".")
    return moment(f"{seconds}.{fraction[:6]:0<6}+00:00")


class DockerApi(http.client.HTTPConnection):
    def __init__(self):
        super().__init__("localhost", timeout=10)

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(SOCKET)

    def get(self, path: str):
        self.request("GET", path)
        return json.loads(self.getresponse().read())


class Recorder(threading.Thread):
    def __init__(self, path: Path):
        super().__init__(daemon=True)
        self.path = path
        self.phase = "setup"
        self.running = True

    def sample(self, api: DockerApi, out) -> None:
        label = json.dumps({"label": [f"com.docker.compose.project={PROJECT}"]})
        now = time.time()
        for c in api.get("/containers/json?filters=" + label.replace(" ", "").replace('"', "%22")):
            stats = api.get(f"/containers/{c['Id']}/stats?stream=false&one-shot=true")
            memory = stats.get("memory_stats", {})
            detail = memory.get("stats", {})
            if "usage" not in memory:
                continue
            used = memory["usage"] - detail["file"] + detail["shmem"]
            service = c["Labels"]["com.docker.compose.service"]
            cpu = stats["cpu_stats"]["cpu_usage"]["total_usage"]
            row = (f"{now:.2f}", self.phase, service, c["Id"][:12], used, cpu)
            out.write(",".join(map(str, row)) + "\n")
        out.flush()

    def run(self) -> None:
        with self.path.open("w") as out:
            out.write("at,phase,service,container,memory,cpu_ns\n")
            while self.running:
                start = time.time()
                api = DockerApi()
                try:
                    self.sample(api, out)
                except OSError, KeyError, ValueError, http.client.HTTPException:
                    pass
                finally:
                    api.close()
                time.sleep(max(0, 2 - (time.time() - start)))


def snapshots(archives: list[Path], start: datetime, end: datetime) -> Iterator[dict]:
    for archive in archives:
        waiting: dict[str, dict] = {}
        with tarfile.open(archive, "r|zst") as tar:
            for member in tar:
                if not member.isfile():
                    continue
                base, kind = member.name.rsplit(".", 1)
                if kind == "json":
                    meta = json.loads(tar.extractfile(member).read())
                    at = fetched_at(meta)
                    if at >= end:
                        return
                    if at < start:
                        continue
                    waiting[base] = {"name": base, "at": at, "meta": meta}
                    if meta["snapshotFile"] is None:
                        yield waiting.pop(base)
                elif base in waiting:
                    snapshot = waiting.pop(base)
                    snapshot["feed"] = gzip.compress(tar.extractfile(member).read(), 1)
                    yield snapshot
        if waiting:
            raise RuntimeError(f"no feed for {sorted(waiting)[:3]} in {archive}")


def release(snapshot: dict) -> float:
    path = DATA / "raw" / f"{snapshot['name']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if "feed" in snapshot:
        (path.parent / snapshot["meta"]["snapshotFile"]).write_bytes(snapshot["feed"])
    partial = path.with_suffix(".part")
    partial.write_text(json.dumps(snapshot["meta"]))
    partial.replace(path)
    return time.time()


class Database:
    def __init__(self):
        self.env = {**os.environ, "POSTGRES_HOST": "127.0.0.1", "POSTGRES_PORT": "55432"}
        self.conn = None

    def query(self, text: str, params=None) -> list[tuple] | None:
        try:
            if self.conn is None or self.conn.closed:
                self.conn = psycopg.connect(conninfo(self.env), autocommit=True, connect_timeout=2)
            return self.conn.execute(text, params).fetchall()
        except psycopg.OperationalError:
            if self.conn is not None:
                self.conn.close()
            self.conn = None
            return None

    def add(self, rider: dict) -> None:
        added = self.query(
            "INSERT INTO engine.watch (a_route_id, a_stop_id, a_arr_plan, b_route_id, b_stop_id,"
            " b_dep_plan, b_last_stop_id) VALUES (%(a_route_id)s, %(from_stop_id)s, %(a_arr_plan)s,"
            " %(b_route_id)s, %(to_stop_id)s, %(b_dep_plan)s, %(b_last_stop_id)s)"
            " RETURNING watch_id",
            rider,
        )
        if added is None:
            raise RuntimeError("could not add a rider")
        rider["watch_id"] = added[0][0]


STATE = """
SELECT (SELECT coalesce(w.trip_updates, 0) >= s.trip_updates FROM rt_snapshot s
        LEFT JOIN rt_snapshot_written w USING (snapshot_id) WHERE s.snapshot_id = %(id)s),
       (SELECT (p.fetched_at, p.snapshot_id) >= (%(at)s, %(id)s) FROM engine.progress p
        WHERE p.source = 'production')
"""


def wait_for(db: Database, snapshot: dict) -> tuple[float, float]:
    limit = time.time() + WAIT_LIMIT
    written = None
    params = {"id": snapshot["name"], "at": snapshot["at"]}
    while time.time() < limit:
        state = db.query(STATE, params)
        now = time.time()
        if state and state[0][0] and written is None:
            written = now
        if state and state[0][1]:
            return written or now, now
        time.sleep(0.05)
    raise TimeoutError(f"{snapshot['name']} not processed after {WAIT_LIMIT} s")


class Day:
    def __init__(self, args):
        self.args = args
        self.out = DATA / args.name
        self.db = Database()
        self.random = random.Random(24)
        self.riders = pl.read_parquet(self.out / "riders.parquet").to_dicts()
        self.recorder = Recorder(self.out / "containers.csv")
        self.log: list[dict] = []
        self.events: list[dict] = []
        self.settings = None
        self.nightly = None

    def set_up(self) -> None:
        for name in ("raw", "follow", "live", "gtfs"):
            shutil.rmtree(DATA / name, ignore_errors=True)
            (DATA / name).mkdir(parents=True)
        inbox = DATA / "gtfs/inbox"
        inbox.mkdir()
        for zip_file in self.args.timetables:
            shutil.copy(zip_file, inbox)
        for day in self.args.history:
            rows = pl.read_parquet(self.args.datasets / f"{day}.parquet", columns=COLUMNS)
            write_counts(self.out if day == self.args.held_back else DATA / "live", day, rows)
        compose("down", "-v")
        self.commit = git_commit()
        compose("build", "-q", "rt-publisher", "rt-sink", "gtfs-loader")
        compose("build", "-q", "--build-arg", f"COMMIT={self.commit}", "engine")
        compose("up", "-d", "--wait", "postgres", "kafka")
        compose("run", "--rm", "-T", "gtfs-loader", stdout=subprocess.DEVNULL)
        self.use(FAST)

    def use(self, settings: dict) -> None:
        if self.settings != settings:
            compose(
                "up",
                "-d",
                "--no-deps",
                "follow",
                "rt-sink",
                "engine",
                env=settings,
                stderr=subprocess.DEVNULL,
            )
            self.settings = settings
            time.sleep(5)

    def add_riders(self, until: datetime) -> None:
        while self.riders and self.riders[0]["add_at"] <= until:
            rider = self.riders.pop(0)
            self.db.add(rider)
            self.added.append(rider)

    def note(self, snapshot: dict, released: float, mode: str) -> None:
        written, done = wait_for(self.db, snapshot)
        open_watches = self.db.query("SELECT count(*) FROM engine.watch WHERE done_at IS NULL")
        self.log.append(
            {
                "snapshot": snapshot["name"],
                "fetched_at": snapshot["at"],
                "trip_updates": snapshot["meta"]["entityCount"] or 0,
                "mode": mode,
                "released": released,
                "written_s": written - released,
                "done_s": done - released,
                "open_watches": open_watches[0][0] if open_watches else None,
            }
        )

    def container(self, service: str) -> str:
        return f"{PROJECT}-{service}-1"

    def interrupt(self, feed: Iterator[dict], first: dict) -> int:
        n = len(self.events)
        service, kind = INTERRUPTED[n % 5], ("kill", "down")[n % 2]
        event = {"service": service, "kind": kind, "snapshot": first["name"], "at": time.time()}
        batch = [first, *itertools.islice(feed, 4 if kind == "down" else 1)]
        self.add_riders(batch[-1]["at"])
        released = []
        if kind == "kill":
            released.append(release(first))
            event["after_s"] = self.random.uniform(0, 4)
            time.sleep(event["after_s"])
            docker("kill", self.container(service))
            docker("start", self.container(service))
            released += [release(snapshot) for snapshot in batch[1:]]
        else:
            docker("kill", self.container(service))
            for snapshot in batch:
                released.append(release(snapshot))
                time.sleep(1)
            docker("start", self.container(service))
        for snapshot, at in zip(batch, released, strict=True):
            self.note(snapshot, at, kind)
        event["back_s"] = time.time() - event["at"]
        self.events.append(event)
        print(f"{first['at']:%d %H:%M} {kind} {service}: {event['back_s']:.0f} s", flush=True)
        return len(batch)

    def start_nightly(self) -> None:
        command = ["docker", "compose", "-p", PROJECT]
        for f in FILES:
            command += ["-f", f]
        command += [
            "--profile",
            "history",
            "run",
            "--rm",
            "-T",
            "history",
            "umstieg.engine.history",
            "--out",
            "/data/datasets/live",
            "--until",
            self.args.nightly_until,
        ]
        self.nightly = {"started": time.time()}
        output = (self.out / "nightly.txt").open("w")
        process = subprocess.Popen(command, cwd=ROOT, stdout=output, stderr=subprocess.STDOUT)

        def wait() -> None:
            self.nightly["exit"] = process.wait()
            self.nightly["seconds"] = time.time() - self.nightly["started"]
            print(f"nightly build: {self.nightly}", flush=True)

        threading.Thread(target=wait, daemon=True).start()

    def run(self) -> None:
        args = self.args
        self.added: list[dict] = []
        self.set_up()
        self.recorder.start()
        feed = snapshots(args.archives, args.start, args.end)
        since_event = 0
        next_at = 0.0
        started = time.time()
        for snapshot in feed:
            at = snapshot["at"]
            if self.nightly is None and args.nightly and at >= args.nightly:
                self.start_nightly()
            building = self.nightly is not None and "exit" not in self.nightly
            real = args.real[0] <= at < args.real[1] or building
            if args.held_back_until and at >= args.held_back_until:
                for f in sorted((self.out / "counts").glob("*.parquet")):
                    shutil.move(f, DATA / "live/counts" / f.name)
            self.use(REAL if real else FAST)
            mode = "build" if building else "real" if real else "step"
            self.recorder.phase = mode
            if args.interrupt[0] <= at < args.interrupt[1]:
                since_event += 1
                if since_event >= args.every:
                    self.recorder.phase = "interrupt"
                    since_event = self.interrupt(feed, snapshot) - 1
                    continue
            self.add_riders(at)
            if real:
                time.sleep(max(0, next_at - time.time()))
                next_at = max(next_at, time.time() - 1) + 60
            self.note(snapshot, release(snapshot), mode)
            if at.minute == 0:
                hours = (time.time() - started) / 3600
                last = self.log[-1]
                print(
                    f"{at:%d %H:%M} after {hours:.2f} h, {last['open_watches']} open,"
                    f" last {last['done_s']:.1f} s",
                    flush=True,
                )
        while self.nightly and "exit" not in self.nightly:
            time.sleep(1)
        self.recorder.running = False
        self.recorder.join()
        self.save()

    def save(self) -> None:
        pl.DataFrame(self.log).write_parquet(self.out / "snapshots.parquet")
        pl.DataFrame(self.added, infer_schema_length=None).write_parquet(self.out / "added.parquet")
        (self.out / "events.json").write_text(json.dumps(self.events, indent=2) + "\n")
        (self.out / "nightly.json").write_text(json.dumps(self.nightly) + "\n")
        for table in ("watch", "score", "alert", "outbox", "outcome"):
            text = "coalesce(inputs::text, '')" if table == "score" else "NULL"
            columns = {
                "outbox": "watch_id, created_at",
                "score": f"watch_id, minutes, snapshot_id,"
                f" fetched_at, p, scored_at, {text} AS inputs",
            }.get(table, "*")
            cur = self.db.conn.execute(f"SELECT {columns} FROM engine.{table}")
            pl.DataFrame(
                cur.fetchall(),
                schema=[c.name for c in cur.description],
                orient="row",
                infer_schema_length=None,
            ).write_parquet(self.out / f"{table}.parquet")
        sizes = self.db.query(
            "SELECT pg_database_size(current_database()),"
            " (SELECT count(*) FROM rt_stop_time_change),"
            " (SELECT count(*) FROM rt_stop_time_latest),"
            " (SELECT count(*) FROM rt_snapshot)"
        )
        names = ("database_bytes", "change_rows", "latest_rows", "snapshots")
        facts = {"commit": self.commit, **dict(zip(names, sizes[0], strict=True))}
        (self.out / "run.json").write_text(json.dumps(facts) + "\n")


def window(text: str) -> tuple[datetime, datetime]:
    start, end = text.split("/")
    return moment(start), moment(end)


NEVER = "1970-01-01T00:00+00:00/1970-01-01T00:00+00:00"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("archives", type=Path, nargs="+")
    parser.add_argument("--start", type=moment, required=True)
    parser.add_argument("--end", type=moment, required=True)
    parser.add_argument("--timetables", type=Path, nargs="+", required=True)
    parser.add_argument("--datasets", type=Path, required=True)
    parser.add_argument("--history", type=date.fromisoformat, nargs="+", required=True)
    parser.add_argument("--held-back", type=date.fromisoformat)
    parser.add_argument("--held-back-until", type=moment)
    parser.add_argument("--real", type=window, default=window(NEVER))
    parser.add_argument("--interrupt", type=window, default=window(NEVER))
    parser.add_argument("--every", type=int, default=10)
    parser.add_argument("--nightly", type=moment)
    parser.add_argument("--nightly-until")
    Day(parser.parse_args()).run()


if __name__ == "__main__":
    main()
