import multiprocessing
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

SECONDS = 5


def spin(until: float) -> None:
    while time.time() < until:
        pass


def measure(model: Path) -> None:
    from umstieg.engine import model as engine_model

    found = engine_model.load(model)["fitted"]["models"]["free", 5]
    rows = np.random.default_rng(0).random((60, found.n_features_in_))
    found.predict_proba(rows)
    wall, cpu, calls = time.perf_counter(), time.process_time(), 0
    while time.perf_counter() - wall < SECONDS:
        found.predict_proba(rows)
        calls += 1
    wall, cpu = time.perf_counter() - wall, time.process_time() - cpu
    print(f"{1000 * wall / calls:8.1f} ms, {1000 * cpu / calls:8.1f} ms of CPU", flush=True)


def main() -> None:
    if sys.argv[1] == "measure":
        measure(Path(sys.argv[2]))
        return
    cores = os.cpu_count()
    print(f"One prediction for 60 connections, {cores} cores", flush=True)
    for busy in (0, cores - 2):
        for threads in (None, 1):
            until = time.time() + 3 * SECONDS
            others = [multiprocessing.Process(target=spin, args=(until,)) for _ in range(busy)]
            for p in others:
                p.start()
            env = dict(os.environ)
            if threads:
                env["OMP_NUM_THREADS"] = str(threads)
            print(f"  {busy} cores busy, {threads or 'default'} threads: ", end="", flush=True)
            subprocess.run([sys.executable, __file__, "measure", sys.argv[1]], env=env, check=True)
            for p in others:
                p.terminate()
                p.join()


if __name__ == "__main__":
    main()
