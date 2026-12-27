import argparse
import os
import subprocess
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import day as first
import polars as pl

DATA = first.ROOT / "data/0025"
TABLES = ("rt_trip_latest", "rt_trip_change", "rt_stop_time_latest", "rt_stop_time_change")
MIGRATED = """
SELECT count(*) FROM information_schema.columns
WHERE table_schema = 'engine' AND table_name = 'watch' AND column_name = 'cancelled_at'
"""
VIRTUAL_MACHINE = "com.apple.Virtualization.VirtualMachine"


def psql(command: str) -> list[str]:
    return [
        "sh",
        "-c",
        f'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "{command}"',
    ]


def processes() -> dict[int, tuple[str, float]]:
    listed = subprocess.run(
        ["ps", "-axo", "pid=,time=,comm="], capture_output=True, text=True, check=True
    )
    out = {}
    for line in listed.stdout.splitlines():
        pid, used, name = line.split(None, 2)
        seconds = 0.0
        for part in used.split(":"):
            seconds = 60 * seconds + float(part)
        out[int(pid)] = (Path(name).name, seconds)
    return out


class Laptop(threading.Thread):
    def __init__(self, path: Path, recorder: first.Recorder):
        super().__init__(daemon=True)
        self.path = path
        self.recorder = recorder

    def run(self) -> None:
        before, then = processes(), time.time()
        with self.path.open("w") as out:
            out.write("at,phase,seconds,cores,top_cores,top\n")
            while True:
                time.sleep(5)
                after, now = processes(), time.time()
                cores = {}
                for pid, (name, used) in after.items():
                    if pid == os.getpid() or name == VIRTUAL_MACHINE:
                        continue
                    if pid in before and before[pid][0] == name:
                        used -= before[pid][1]
                    cores[name] = cores.get(name, 0) + max(0, used) / (now - then)
                top = max(cores, key=cores.get)
                row = f"{now:.1f},{self.recorder.phase},{now - then:.1f}"
                out.write(f'{row},{sum(cores.values()):.2f},{cores[top]:.2f},"{top}"\n')
                out.flush()
                before, then = after, now


class Morning(first.Day):
    def set_up(self) -> None:
        super().set_up()
        while not (self.db.query(MIGRATED) or [(0,)])[0][0]:
            time.sleep(1)
        started = time.time()
        self.copy_earlier_rows()
        print(f"copied the rows before {self.args.start:%d %H:%M}: {time.time() - started:.0f} s")
        Laptop(self.out / "laptop.csv", self.recorder).start()

    def copy_earlier_rows(self) -> None:
        start = self.args.start
        days = [start.date() - timedelta(days=i) for i in (2, 1, 0)]
        for day in days:
            self.db.query("SELECT rt_ensure_partitions(%s)", (day,))
        main = ["docker", "compose"]
        subprocess.run([*main, "up", "-d", "--wait", "postgres"], cwd=first.ROOT, check=True)
        for table in TABLES:
            rows = (
                f"SELECT * FROM {table} WHERE source = 'production'"
                f" AND service_date BETWEEN '{days[0]}' AND '{days[-1]}'"
                f" AND fetched_at < '{start.isoformat()}'"
            )
            source = subprocess.Popen(
                [*main, "exec", "-T", "postgres"]
                + psql(f"COPY ({rows}) TO STDOUT (FORMAT binary)"),
                cwd=first.ROOT,
                stdout=subprocess.PIPE,
            )
            subprocess.run(
                ["docker", "exec", "-i", self.container("postgres")]
                + psql(f"COPY {table} FROM STDIN (FORMAT binary)"),
                stdin=source.stdout,
                check=True,
            )
            if source.wait():
                raise RuntimeError(f"could not read {table}")
            self.db.conn.execute(f"VACUUM ANALYZE {table}")
        subprocess.run([*main, "stop", "postgres"], cwd=first.ROOT, check=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("archives", type=Path, nargs="+")
    parser.add_argument("--start", type=first.moment, required=True)
    parser.add_argument("--end", type=first.moment, required=True)
    parser.add_argument("--timetables", type=Path, nargs="+", required=True)
    parser.add_argument("--datasets", type=Path, required=True)
    parser.add_argument("--history", type=date.fromisoformat, nargs="+", required=True)
    parser.add_argument("--riders", type=Path, required=True)
    parser.add_argument("--riders-from", type=first.moment, required=True)
    parser.add_argument("--real", type=first.window, required=True)
    parser.add_argument("--nightly", type=first.moment, required=True)
    parser.add_argument("--nightly-until", required=True)
    parser.set_defaults(
        held_back=None, held_back_until=None, interrupt=first.window(first.NEVER), every=10
    )
    args = parser.parse_args()

    first.DATA = DATA
    first.PROJECT = "umstieg-0025"
    first.FILES = ("compose.yaml", "deploy/compose.yaml", "docs/experiments/0025/compose.yaml")
    out = DATA / args.name
    out.mkdir(parents=True, exist_ok=True)
    riders = pl.read_parquet(args.riders).with_row_index("rider")
    within = pl.col("add_at").is_between(args.riders_from, args.end)
    riders.filter(within).write_parquet(out / "riders.parquet")

    print(f"started {datetime.now():%H:%M}", flush=True)
    Morning(args).run()
    first.compose("stop")


if __name__ == "__main__":
    main()
