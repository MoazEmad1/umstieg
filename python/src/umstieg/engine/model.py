import argparse
import json
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path

import joblib
import sklearn

from umstieg.baselines import HORIZONS, days_between
from umstieg.decision import training

FILE = "model.joblib"
FACTS = "model.json"


def commit() -> str:
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=no"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return head + ("-dirty" if dirty else "")


def save(out_dir: Path, fitted: dict, floor: dict, margins: dict, facts: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump({"fitted": fitted, "floor": floor, "margins": margins}, out_dir / FILE)
    facts = {
        **facts,
        "sklearn": sklearn.__version__,
        "floors": {str(h): floor[h] for h in HORIZONS},
        "margins": [
            {"subset": s, "k": k, "minutes": h, "seconds": m} for (s, k, h), m in margins.items()
        ],
    }
    (out_dir / FACTS).write_text(json.dumps(facts, indent=2) + "\n")


def load(out_dir: Path) -> dict:
    facts = json.loads((out_dir / FACTS).read_text())
    if facts["sklearn"] != sklearn.__version__:
        raise RuntimeError(
            f"model saved with scikit-learn {facts['sklearn']}, running {sklearn.__version__}"
        )
    return {**joblib.load(out_dir / FILE), "facts": facts}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Train the model the engine uses and save it.")
    parser.add_argument("train_first", type=date.fromisoformat)
    parser.add_argument("train_last", type=date.fromisoformat)
    parser.add_argument("--history-days", type=int, default=7)
    parser.add_argument("--train-rows", type=int, default=4_000_000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--data", type=Path, default=Path("../data/datasets/transfers"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    days = days_between(args.train_first, args.train_last)
    fitted, floor, margins, n = training(
        args.data, days, args.history_days, args.train_rows, args.seed
    )
    facts = {
        "commit": commit(),
        "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "train_first": days[0].isoformat(),
        "train_last": days[-1].isoformat(),
        "rows": n,
        "seed": args.seed,
        "history_days": args.history_days,
        "rounds": {str(h): int(fitted["models"][("free", h)].n_iter_) for h in HORIZONS},
    }
    save(args.out, fitted, floor, margins, facts)
    print(json.dumps({k: facts[k] for k in ("commit", "rows", "rounds")}))


if __name__ == "__main__":
    main()
