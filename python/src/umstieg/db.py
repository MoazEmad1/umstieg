import os
from collections.abc import Mapping

import psycopg


def conninfo(env: Mapping[str, str] = os.environ) -> str:
    return psycopg.conninfo.make_conninfo(
        host=env.get("POSTGRES_HOST", "localhost"),
        port=env.get("POSTGRES_PORT", "5432"),
        dbname=env.get("POSTGRES_DB", "umstieg"),
        user=env.get("POSTGRES_USER", "umstieg"),
        password=env["POSTGRES_PASSWORD"],
    )


def connect(env: Mapping[str, str] = os.environ) -> psycopg.Connection:
    return psycopg.connect(conninfo(env))
