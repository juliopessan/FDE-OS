"""The same SQLite file the Next app reads.

There is no ORM here on purpose. The schema is owned by Drizzle in
platform/src/lib/db/schema.ts and migrated from there; this module reads and
writes those tables and nothing else. A second definition of the same schema
would be a second thing to keep in step.

Column names are snake_case on disk and camelCase in the app, because Drizzle
maps them. Rows come out of here in the camelCase shape the renderer expects,
so the boundary is crossed once, here.
"""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .calc import DEFAULT_BUFFER_PCT, DEFAULT_WEEKLY_HOURS, Assumptions, Calculation

#: nanoid's default alphabet and length, so ids from either runtime look alike.
_ID_ALPHABET = "useandom-26T198340PX75pxJACKVERYMINDBUSHWOLF_GQZbfghjklqvwyzrict"


def new_id(size: int = 21) -> str:
    return "".join(secrets.choice(_ID_ALPHABET) for _ in range(size))


def now_iso() -> str:
    """The ISO-8601 stamp the app writes, so both runtimes sort together."""
    return _iso(datetime.now(timezone.utc))


_PLATFORM_DIR = Path(__file__).resolve().parents[2] / "platform"


def default_db_path() -> Path:
    """The database the app is using.

    FDE_DB_PATH first, for pointing the engine alone somewhere else. Then the
    app's own DATABASE_URL, which the engine inherits when the app spawns it —
    without reading it, an app started against another file would show one
    database while the engine wrote to platform/local.db. Relative `file:`
    URLs resolve against platform/, which is where the app runs.

    The engine is a sibling of the app rather than a service with its own
    store: the engagement data belongs to whoever is running the pipeline, and
    it stays on their machine either way.
    """
    if env := os.environ.get("FDE_DB_PATH"):
        return Path(env).expanduser()
    url = os.environ.get("DATABASE_URL", "")
    if url.startswith("file:"):
        path = Path(url.removeprefix("file:")).expanduser()
        return path if path.is_absolute() else (_PLATFORM_DIR / path).resolve()
    return _PLATFORM_DIR / "local.db"


def default_env_path() -> Path:
    """platform/.env.local, unless FDE_ENV_FILE says otherwise.

    Deliberately not derived from the database path. The keys belong to the
    app, the database is just data, and pointing --db at a copy must not take
    the credentials with it.
    """
    if env := os.environ.get("FDE_ENV_FILE"):
        return Path(env).expanduser()
    return _PLATFORM_DIR / ".env.local"


def connect(path: Path | None = None) -> sqlite3.Connection:
    resolved = path or default_db_path()
    if not resolved.exists():
        raise FileNotFoundError(
            f"No engagement database at {resolved}. "
            "Run the Next app once to create it, or set FDE_DB_PATH."
        )
    conn = sqlite3.connect(resolved, isolation_level=None)
    conn.row_factory = sqlite3.Row
    return conn


def get_engagement(conn: sqlite3.Connection, engagement_id: str) -> dict[str, object]:
    row = conn.execute(
        "SELECT * FROM engagements WHERE id = ?", (engagement_id,)
    ).fetchone()
    if row is None:
        raise LookupError(f"Engagement not found: {engagement_id}")
    return {
        "id": row["id"],
        "customerName": row["customer_name"],
        "industry": row["industry"],
        "companySize": row["company_size"],
        "objective": row["objective"],
        "currentBaseline": row["current_baseline"],
        "constraints": row["constraints"],
        "rawIntake": row["raw_intake"],
        "phase": row["phase"],
        "status": row["status"],
    }


def get_assumptions(conn: sqlite3.Connection, engagement_id: str) -> Assumptions:
    """What the operator set for this engagement, with the method's defaults."""
    row = conn.execute(
        "SELECT hourly_rate, rate_currency, weekly_hours, buffer_pct"
        " FROM engagements WHERE id = ?",
        (engagement_id,),
    ).fetchone()
    if row is None:
        raise LookupError(f"Engagement not found: {engagement_id}")
    return Assumptions(
        hourly_rate=row["hourly_rate"],
        currency=row["rate_currency"] or "USD",
        weekly_hours=row["weekly_hours"] or DEFAULT_WEEKLY_HOURS,
        buffer_pct=(
            DEFAULT_BUFFER_PCT if row["buffer_pct"] is None else row["buffer_pct"]
        ),
    )


def insert_calculation(
    conn: sqlite3.Connection, *, engagement_id: str, run_id: str, calculation: Calculation
) -> None:
    """Keep the inputs beside the results, so a figure can always be redone."""
    conn.execute(
        "INSERT INTO calculations (id, engagement_id, run_id, kind, inputs_json,"
        " results_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            new_id(), engagement_id, run_id, calculation.kind,
            json.dumps(calculation.inputs), json.dumps(calculation.results), now_iso(),
        ),
    )


def get_calculation(conn: sqlite3.Connection, run_id: str) -> dict | None:
    """The results calculated for one agent run, if that run had any."""
    row = conn.execute(
        "SELECT results_json FROM calculations WHERE run_id = ?", (run_id,)
    ).fetchone()
    return json.loads(row["results_json"]) if row else None


def staffing_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT id, customer_name, start_date FROM engagements"
        " ORDER BY start_date IS NULL, start_date, created_at DESC"
    ).fetchall()


def role_capacity(conn: sqlite3.Connection) -> dict[str, float]:
    """Hours available per week, for the roles the operator has set."""
    return {r["role"]: r["weekly_hours"] for r in conn.execute("SELECT * FROM role_capacity")}


def record_model_call(
    conn: sqlite3.Connection,
    *,
    engagement_id: str | None,
    purpose: str,
    model: str,
    prompt_tokens: int | None,
    completion_tokens: int | None,
) -> str:
    """A billed call that is not an agent's own phase run.

    The synthesis, the brief extraction and corrections have no phase_runs row,
    so their cost used to appear nowhere.
    """
    call_id = new_id()
    conn.execute(
        "INSERT INTO model_calls (id, engagement_id, purpose, model, prompt_tokens,"
        " completion_tokens, completed_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (call_id, engagement_id, purpose, model, prompt_tokens, completion_tokens, now_iso()),
    )
    return call_id


def set_engagement_phase(
    conn: sqlite3.Connection, engagement_id: str, phase: str, status: str | None = None
) -> None:
    if status is None:
        conn.execute(
            "UPDATE engagements SET phase = ?, updated_at = ? WHERE id = ?",
            (phase, now_iso(), engagement_id),
        )
    else:
        conn.execute(
            "UPDATE engagements SET phase = ?, status = ?, updated_at = ? WHERE id = ?",
            (phase, status, now_iso(), engagement_id),
        )


class RunInProgressError(RuntimeError):
    """Another engine process is already working on this engagement."""


#: How long a claim survives without a heartbeat before it is presumed dead.
#: The heartbeat is `updated_at`, refreshed at every agent start. One agent is
#: at most two 90-second calls (Gemini, then the Haiku fallback), so ten
#: minutes of silence means the process is gone, not slow.
CLAIM_STALE_AFTER = timedelta(minutes=10)


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def claim_engagement(conn: sqlite3.Connection, engagement_id: str) -> str:
    """Mark an engagement as being worked on, or refuse. Returns the prior status.

    A single conditional UPDATE is the lock, so two callers racing for the same
    engagement cannot both win: SQLite applies one, and the other matches no
    row. Without it, a second browser tab — or a reload followed by another
    click — started a second full pipeline beside the first, paying for every
    agent twice and interleaving both attempts in phase_runs.

    A claim older than CLAIM_STALE_AFTER is taken over rather than honoured.
    The only way a claim outlives its process is a hard kill, and the
    alternative is an engagement nobody can ever run again.
    """
    prior = str(get_engagement(conn, engagement_id)["status"])
    now = datetime.now(timezone.utc)
    # Both sides of the comparison are written by this module in the same ISO
    # format, because only this module ever sets status = 'running'.
    claimed = conn.execute(
        "UPDATE engagements SET status = 'running', updated_at = ?"
        " WHERE id = ? AND (status != 'running' OR updated_at < ?)",
        (_iso(now), engagement_id, _iso(now - CLAIM_STALE_AFTER)),
    ).rowcount
    if not claimed:
        raise RunInProgressError(
            "A pipeline run is already in progress for this engagement. "
            "Wait for it to finish; the page updates on its own."
        )

    # Holding the claim means nothing else is running, so any phase still
    # marked 'running' belongs to a process that died. Left alone, the
    # dashboard would show it spinning forever.
    conn.execute(
        "UPDATE phase_runs SET status = 'failed', completed_at = ?,"
        " error_message = 'Interrupted: the engine stopped before this phase finished.'"
        " WHERE engagement_id = ? AND status = 'running'",
        (_iso(now), engagement_id),
    )
    # Taking over a stale claim: the engagement was mid-run, not finished.
    return prior if prior != "running" else "active"


def release_engagement(
    conn: sqlite3.Connection, engagement_id: str, status: str
) -> None:
    conn.execute(
        "UPDATE engagements SET status = ?, updated_at = ? WHERE id = ?",
        (status, now_iso(), engagement_id),
    )


def start_phase_run(
    conn: sqlite3.Connection,
    *,
    engagement_id: str,
    phase_key: str,
    agent_key: str,
    agent_name: str,
    model: str,
) -> tuple[str, str]:
    """Insert a running row and return (run_id, started_at)."""
    run_id, started_at = new_id(), now_iso()
    conn.execute(
        "INSERT INTO phase_runs (id, engagement_id, phase_key, agent_key, agent_name,"
        " status, model, started_at) VALUES (?, ?, ?, ?, ?, 'running', ?, ?)",
        (run_id, engagement_id, phase_key, agent_key, agent_name, model, started_at),
    )
    return run_id, started_at


def complete_phase_run(
    conn: sqlite3.Connection,
    run_id: str,
    *,
    model: str,
    output_markdown: str,
    prompt_tokens: int | None,
    completion_tokens: int | None,
) -> str:
    completed_at = now_iso()
    conn.execute(
        "UPDATE phase_runs SET status = 'completed', model = ?, output_markdown = ?,"
        " prompt_tokens = ?, completion_tokens = ?, completed_at = ? WHERE id = ?",
        (
            model,
            output_markdown,
            prompt_tokens,
            completion_tokens,
            completed_at,
            run_id,
        ),
    )
    return completed_at


def fail_phase_run(conn: sqlite3.Connection, run_id: str, message: str) -> None:
    conn.execute(
        "UPDATE phase_runs SET status = 'failed', error_message = ?, completed_at = ?"
        " WHERE id = ?",
        (message, now_iso(), run_id),
    )


def completed_runs(conn: sqlite3.Connection, engagement_id: str) -> list[sqlite3.Row]:
    """Every completed attempt, oldest first, so the last one per agent wins."""
    return conn.execute(
        "SELECT * FROM phase_runs WHERE engagement_id = ? AND output_markdown IS NOT NULL"
        " AND completed_at IS NOT NULL ORDER BY completed_at",
        (engagement_id,),
    ).fetchall()


def next_report_version(conn: sqlite3.Connection, engagement_id: str) -> int:
    row = conn.execute(
        "SELECT MAX(version) AS v FROM reports WHERE engagement_id = ?",
        (engagement_id,),
    ).fetchone()
    return (row["v"] or 0) + 1


def insert_report(
    conn: sqlite3.Connection,
    *,
    engagement_id: str,
    version: int,
    executive_summary_markdown: str,
) -> str:
    """Store a synthesis result. No HTML — see render_report in pipeline.py.

    The rendered document is never written here. Rendering is deterministic
    and free (no model call), so it happens at read time from this markdown
    plus the stored phase artifacts — a template or sanitiser fix then
    reaches every report ever generated, not just the next one.
    """
    report_id = new_id()
    conn.execute(
        "INSERT INTO reports (id, engagement_id, version, executive_summary_markdown)"
        " VALUES (?, ?, ?, ?)",
        (report_id, engagement_id, version, executive_summary_markdown),
    )
    return report_id


def latest_report(
    conn: sqlite3.Connection, engagement_id: str
) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM reports WHERE engagement_id = ? ORDER BY version DESC LIMIT 1",
        (engagement_id,),
    ).fetchone()
