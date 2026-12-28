"""Database configuration and SQLite migration compatibility."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse


def get_database_url() -> str:
    return os.environ.get(
        "GEOINSIGHT_DATABASE_URL",
        f"sqlite:///{Path(os.environ.get('GEOINSIGHT_DATA_DIR', str(Path(__file__).resolve().parents[1] / 'data'))) / 'geoinsight.sqlite3'}",
    )


def is_sqlite() -> bool:
    return get_database_url().startswith("sqlite:")


def sqlite_path() -> Path:
    url = get_database_url()
    if not url.startswith("sqlite"):
        raise RuntimeError("SQLite path is unavailable for a PostgreSQL configuration")
    parsed = urlparse(url)
    path = parsed.path
    if parsed.netloc:
        path = parsed.netloc + path
    if path.startswith("/") and os.name == "nt" and len(path) > 2 and path[2] == ":":
        path = path[1:]
    return Path(path)


def connect_sqlite() -> sqlite3.Connection:
    path = sqlite_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


@contextmanager
def sqlite_transaction():
    connection = connect_sqlite()
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
