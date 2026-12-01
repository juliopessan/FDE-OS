"""The command line as the Next app calls it.

The app parses the whole of stdout as one JSON object, and it opens whichever
database the engine resolves. Both are contracts with a caller that cannot see
the engine's code, so they are tested through `main` the way the app reaches it.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from fde_engine.cli import main

DB_ENV = ("FDE_DB_PATH", "DATABASE_URL")


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # No real platform/.env.local: the CLI reads it into the environment, and a
    # test must not pick up a developer's keys or database.
    monkeypatch.setenv("FDE_ENV_FILE", str(tmp_path / "absent.env"))
    for name in DB_ENV:
        monkeypatch.delenv(name, raising=False)


def test_roster_prints_exactly_one_json_object(capsys):
    code = main(["roster"])
    out = capsys.readouterr().out

    assert code == 0
    # json.loads rejects anything before or after the object, so a stray print
    # or a second payload fails here rather than in the app.
    payload = json.loads(out)
    assert payload["ok"] is True
    assert len(payload["agents"]) == 9
    assert len(out.splitlines()) == 1


def test_the_db_flag_beats_both_environment_variables(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys
):
    chosen = tmp_path / "chosen.db"
    sqlite3.connect(chosen).close()
    monkeypatch.setenv("FDE_DB_PATH", str(tmp_path / "from-engine-env.db"))
    monkeypatch.setenv("DATABASE_URL", f"file:{tmp_path / 'from-app-env.db'}")

    # The two env paths do not exist. If the CLI opened either of them instead
    # of --db, connect() would fail with "No engagement database at ...". A
    # wrong agent key is refused before any table is read, so the error names
    # the agent and proves the --db file was the one opened.
    code = main(["--db", str(chosen), "repair", "eng-1", "no-such-agent"])
    payload = json.loads(capsys.readouterr().out)

    assert code == 1
    assert payload["ok"] is False
    assert payload["error"].startswith("Unknown agent: no-such-agent")
