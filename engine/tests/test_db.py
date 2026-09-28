"""Which database the engine opens.

The app and the engine must agree on it, or the dashboard shows one file while
the pipeline writes another — with no error anywhere, since both files are
valid databases.
"""

from pathlib import Path

import pytest

from fde_engine import db


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FDE_DB_PATH", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)


def test_defaults_to_the_platform_database():
    assert db.default_db_path() == db._PLATFORM_DIR / "local.db"


def test_follows_the_app_database_url(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("DATABASE_URL", f"file:{tmp_path / 'copy.db'}")
    assert db.default_db_path() == tmp_path / "copy.db"


def test_a_relative_url_resolves_where_the_app_runs(monkeypatch):
    # The app's .env.local says file:./local.db, relative to platform/, while
    # the engine runs with engine/ as its working directory.
    monkeypatch.setenv("DATABASE_URL", "file:./local.db")
    assert db.default_db_path() == db._PLATFORM_DIR / "local.db"


def test_the_engine_override_wins(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("DATABASE_URL", "file:./local.db")
    monkeypatch.setenv("FDE_DB_PATH", str(tmp_path / "engine-only.db"))
    assert db.default_db_path() == tmp_path / "engine-only.db"
