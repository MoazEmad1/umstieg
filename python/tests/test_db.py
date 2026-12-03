import pytest
from psycopg.conninfo import conninfo_to_dict

from umstieg.db import conninfo


def test_defaults_point_at_local_postgres():
    parts = conninfo_to_dict(conninfo({"POSTGRES_PASSWORD": "secret"}))

    assert parts == {
        "host": "localhost",
        "port": "5432",
        "dbname": "umstieg",
        "user": "umstieg",
        "password": "secret",
    }


def test_env_overrides_defaults():
    env = {
        "POSTGRES_HOST": "db",
        "POSTGRES_PORT": "6543",
        "POSTGRES_DB": "other",
        "POSTGRES_USER": "reader",
        "POSTGRES_PASSWORD": "pw with space",
    }

    parts = conninfo_to_dict(conninfo(env))

    assert parts["host"] == "db"
    assert parts["port"] == "6543"
    assert parts["dbname"] == "other"
    assert parts["user"] == "reader"
    assert parts["password"] == "pw with space"


def test_password_is_required():
    with pytest.raises(KeyError):
        conninfo({})
