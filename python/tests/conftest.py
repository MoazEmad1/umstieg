import os
import uuid
from pathlib import Path

import psycopg
import pytest

from umstieg.db import conninfo

MIGRATIONS = [
    Path(__file__).parents[2]
    / "services/gtfs-loader/src/main/resources/db/migration/V1__static_timetable.sql",
    Path(__file__).parents[2]
    / "services/gtfs-loader/src/main/resources/db/migration/V2__departures_by_stop.sql",
    Path(__file__).parents[2]
    / "services/rt-sink/src/main/resources/db/migration/V1__realtime_changes.sql",
    Path(__file__).parents[2]
    / "services/rt-sink/src/main/resources/db/migration/V2__alert_engine.sql",
    Path(__file__).parents[2]
    / "services/rt-sink/src/main/resources/db/migration/V3__snapshot_written.sql",
    Path(__file__).parents[2]
    / "services/rt-sink/src/main/resources/db/migration/V4__watch_plan.sql",
    Path(__file__).parents[2]
    / "services/rt-sink/src/main/resources/db/migration/V5__cancellations.sql",
    Path(__file__).parents[2]
    / "services/rt-sink/src/main/resources/db/migration/V6__drop_old_days.sql",
    Path(__file__).parents[2]
    / "services/rt-sink/src/main/resources/db/migration/V7__late_watches.sql",
    Path(__file__).parents[2]
    / "services/rt-sink/src/main/resources/db/migration/V8__random_connections.sql",
    Path(__file__).parents[2] / "services/rt-sink/src/main/resources/db/migration/V9__riders.sql",
    Path(__file__).parents[2] / "services/rt-sink/src/main/resources/db/migration/V10__routes.sql",
]


@pytest.fixture
def db():
    if "POSTGRES_PASSWORD" not in os.environ:
        pytest.skip("POSTGRES_PASSWORD is not set")
    name = f"umstieg_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(conninfo(), autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    try:
        with psycopg.connect(conninfo({**os.environ, "POSTGRES_DB": name})) as conn:
            for migration in MIGRATIONS:
                conn.execute(migration.read_text())
            conn.commit()
            yield conn
    finally:
        with psycopg.connect(conninfo(), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
