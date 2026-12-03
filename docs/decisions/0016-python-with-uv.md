# 0016: Python with uv for Phase 2

Status: Accepted · 2026-12-03

## Context
0001 said Python comes in with Phase 2 and that the two sides share data through Postgres, not code. Phase 2 builds transfer datasets from weeks of change rows, trains and checks models, and ends in reports like 0006, with predictions written first. So I need an environment anyone can rebuild exactly, experiments that run with one command, and tests in CI. A day in Postgres is about 1.5 GB (0005) and the 0006 query took about a minute per day, so I don't want every training run to read Postgres again.

## Decision
- Python 3.15, managed with uv. One `pyproject.toml` and `uv.lock` in `python/`. Versions checked on 2026-12-03: Python 3.15.2, uv 0.13.12.
- The code is a package under `python/`, with pytest for tests and ruff for linting. Experiments run through make targets that call `uv run`, like the Phase 1 ones.
- Python runs on my machine, not in Docker, and connects to Postgres on localhost with the credentials from `.env`.
- Datasets are built in two steps. A make target runs SQL in Postgres and writes Parquet files under `data/datasets/`, which is not committed. Next to each file is a small manifest with the days it covers, the SQL it came from and the row count. Training and reports only read Parquet.
- Libraries to start with: polars and pyarrow for the data, psycopg to read Postgres, scikit-learn for baselines, calibration curves and the Brier score, matplotlib for figures saved next to the reports. Anything bigger, like a gradient boosting library, gets its own ADR when I need it.
- CI gets a Python job: `astral-sh/setup-uv`, `uv sync --locked`, ruff and pytest.
- Notebooks only for quick looks. They are never committed as a result.

## Alternatives
- pip with a venv and `requirements.txt`: well known, but no real lock file without adding pip-tools.
- Poetry: has a lock file, but is slower and adds nothing I need over uv.
- Querying Postgres on every run: one step less, but slow on weeks of data, and the inputs of a result are harder to pin down.
- Notebooks as the main results: good for plots, but hard to test, diff and rerun with one command.
- Python in Docker like the Java services: the same everywhere, but a slower edit loop. I can add an image later if CI or the product needs one.

## Consequences
There are two languages and two CI jobs now, as 0001 expected. Parquet files are derived and can always be rebuilt from Postgres and the archives; the manifest says how. The tables Python reads need to be described in one place. Python 3.15 is new: if a library I need has no wheels for it, I'll step back to 3.14 and say so here.
