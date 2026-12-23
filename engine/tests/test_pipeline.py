"""The pipeline's bookkeeping, with the model replaced by a fake.

What is under test here is everything around the model calls: which agents run,
what they are given as context, what is persisted, and who may run at all. A
real call costs money and answers differently every time, and none of these
properties depend on what the answer says.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from fde_engine import db as store
from fde_engine import pipeline
from fde_engine.llm_client import GenerateResult
from fde_engine.roster import agent_roster

# The tables as platform/src/lib/db/migrate.ts creates them, trimmed to what
# the engine touches. Drizzle owns the real schema; this is only a fixture.
SCHEMA = """
CREATE TABLE engagements (
  id TEXT PRIMARY KEY, customer_name TEXT NOT NULL, industry TEXT,
  company_size TEXT, objective TEXT NOT NULL, current_baseline TEXT,
  constraints TEXT, raw_intake TEXT, hourly_rate REAL, rate_currency TEXT,
  weekly_hours REAL, buffer_pct REAL, start_date TEXT,
  phase TEXT NOT NULL DEFAULT 'qualification',
  status TEXT NOT NULL DEFAULT 'active',
  created_at TEXT NOT NULL DEFAULT (current_timestamp),
  updated_at TEXT NOT NULL DEFAULT (current_timestamp)
);
CREATE TABLE phase_runs (
  id TEXT PRIMARY KEY, engagement_id TEXT NOT NULL, phase_key TEXT NOT NULL,
  agent_key TEXT NOT NULL, agent_name TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending', model TEXT, output_markdown TEXT,
  prompt_tokens INTEGER, completion_tokens INTEGER, error_message TEXT,
  started_at TEXT, completed_at TEXT,
  created_at TEXT NOT NULL DEFAULT (current_timestamp)
);
CREATE TABLE reports (
  id TEXT PRIMARY KEY, engagement_id TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1, executive_summary_markdown TEXT,
  html_content TEXT, generated_at TEXT NOT NULL DEFAULT (current_timestamp)
);
"""

SCHEMA += """
CREATE TABLE calculations (
  id TEXT PRIMARY KEY, engagement_id TEXT NOT NULL, run_id TEXT NOT NULL,
  kind TEXT NOT NULL, inputs_json TEXT NOT NULL, results_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE role_capacity (role TEXT PRIMARY KEY, weekly_hours REAL NOT NULL);
CREATE TABLE model_calls (
  id TEXT PRIMARY KEY, engagement_id TEXT, purpose TEXT NOT NULL,
  model TEXT NOT NULL, prompt_tokens INTEGER, completion_tokens INTEGER,
  completed_at TEXT NOT NULL
);
"""

ESTIMATE_BLOCK = """```json fde-estimate
{"phases": [{"name": "Assessment", "tasks": [{"task": "Map the process",
"role": "fde", "optimistic": 4, "mostLikely": 8, "pessimistic": 12}]}]}
```"""
ROI_BLOCK = """```json fde-roi
{"volumePerMonth": {"value": 600, "basis": "b"}, "minutesPerItem": {"value": 10, "basis": "b"},
"hourlyRate": null, "costPerItem": 0, "fixedMonthlyCost": 100, "scenarios": {
"conservative": {"autonomousShare": 0.2, "minutesPerAutonomousItem": 0, "minutesPerException": 8},
"expected": {"autonomousShare": 0.5, "minutesPerAutonomousItem": 0, "minutesPerException": 6},
"optimistic": {"autonomousShare": 0.8, "minutesPerAutonomousItem": 0, "minutesPerException": 5}}}
```"""

ENGAGEMENT = "eng-1"
AGENTS = [a.key for a in agent_roster()]


class FakeModel:
    """Answers every call with a numbered artifact, or fails on a chosen call."""

    def __init__(self) -> None:
        self.prompts: list[str] = []
        self.fail_on: int | None = None
        #: Blocks to hand back instead of good ones, one per call that owes one.
        self.bad_blocks: list[str] = []

    def __call__(
        self, *, system: str, prompt: str, max_tokens: int, artifact: bool = False
    ) -> GenerateResult:
        self.prompts.append(prompt)
        n = len(self.prompts)
        if n == self.fail_on:
            raise TimeoutError(f"call {n} timed out")
        text = f"ARTIFACT-{n}"
        for kind, block in (("estimate", ESTIMATE_BLOCK), ("roi", ROI_BLOCK)):
            if f"```json fde-{kind}" in system:
                text += "\n\n" + (self.bad_blocks.pop(0) if self.bad_blocks else block)
        return GenerateResult(text=text, model="fake", prompt_tokens=100, completion_tokens=10)


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    path = tmp_path / "local.db"
    sqlite3.connect(path).executescript(SCHEMA)
    connection = store.connect(path)
    connection.execute(
        "INSERT INTO engagements (id, customer_name, objective) VALUES (?, ?, ?)",
        (ENGAGEMENT, "Acme", "Automate invoice triage"),
    )
    return connection


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> FakeModel:
    fake = FakeModel()
    monkeypatch.setattr(pipeline, "generate_text", fake)
    return fake


def status(conn: sqlite3.Connection) -> str:
    return conn.execute(
        "SELECT status FROM engagements WHERE id = ?", (ENGAGEMENT,)
    ).fetchone()[0]


def report_versions(conn: sqlite3.Connection) -> list[int]:
    return [
        r[0]
        for r in conn.execute(
            "SELECT version FROM reports WHERE engagement_id = ? ORDER BY version",
            (ENGAGEMENT,),
        )
    ]


def test_a_fresh_run_calls_every_agent_then_the_synthesis(conn, model):
    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)

    assert len(model.prompts) == len(AGENTS) + 1
    assert status(conn) == "completed"
    assert report_versions(conn) == [1]
    # Each agent reads everything before it.
    assert "ARTIFACT-8" in model.prompts[8]


def test_a_failed_run_leaves_the_engagement_resumable(conn, model):
    model.fail_on = 5

    with pytest.raises(TimeoutError):
        pipeline.run_engagement_pipeline(conn, ENGAGEMENT)

    assert status(conn) == "active"
    failed = conn.execute(
        "SELECT agent_key FROM phase_runs WHERE status = 'failed'"
    ).fetchall()
    assert [r[0] for r in failed] == [AGENTS[4]]


def test_running_again_resumes_at_the_agent_that_failed(conn, model):
    model.fail_on = 5
    with pytest.raises(TimeoutError):
        pipeline.run_engagement_pipeline(conn, ENGAGEMENT)

    model.prompts.clear()
    model.fail_on = None
    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)

    # Agents five to nine, then the synthesis. The first four are not re-paid.
    assert len(model.prompts) == len(AGENTS) - 4 + 1
    # And the resumed agent still sees the four stored artifacts as context.
    for n in range(1, 5):
        assert f"ARTIFACT-{n}" in model.prompts[0]
    assert status(conn) == "completed"


def test_each_report_is_a_new_version(conn, model):
    # Two runs: the pipeline used to hard-code version 1, so the second one
    # stored a duplicate "version 1" that regenerate-report never did.
    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)
    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)
    pipeline.regenerate_report(conn, ENGAGEMENT)

    assert report_versions(conn) == [1, 2, 3]
    # Regenerating does not demote a finished engagement.
    assert status(conn) == "completed"


def test_a_second_caller_is_refused_while_a_run_holds_the_engagement(conn, model):
    store.claim_engagement(conn, ENGAGEMENT)

    with pytest.raises(store.RunInProgressError):
        pipeline.run_engagement_pipeline(conn, ENGAGEMENT)

    assert model.prompts == []
    # The refusal must not release the claim it did not take.
    assert status(conn) == "running"


def test_a_stale_claim_is_taken_over_and_its_orphans_closed(conn, model):
    long_ago = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(
        timespec="milliseconds"
    ).replace("+00:00", "Z")
    conn.execute(
        "UPDATE engagements SET status = 'running', updated_at = ? WHERE id = ?",
        (long_ago, ENGAGEMENT),
    )
    conn.execute(
        "INSERT INTO phase_runs (id, engagement_id, phase_key, agent_key, agent_name,"
        " status, started_at) VALUES ('orphan', ?, 'qualification', ?, 'Q', 'running', ?)",
        (ENGAGEMENT, AGENTS[0], long_ago),
    )

    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)

    orphan = conn.execute(
        "SELECT status, error_message FROM phase_runs WHERE id = 'orphan'"
    ).fetchone()
    assert orphan[0] == "failed"
    assert "Interrupted" in orphan[1]
    assert status(conn) == "completed"


def test_repair_reruns_downstream_and_keeps_the_status(conn, model):
    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)
    model.prompts.clear()

    repaired = pipeline.repair_phase(conn, ENGAGEMENT, "architect")

    assert repaired == AGENTS[AGENTS.index("architect"):]
    assert len(model.prompts) == len(repaired)  # no synthesis on a repair
    assert status(conn) == "completed"


def test_render_report_needs_no_model_call(conn, model):
    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)
    model.prompts.clear()

    html = pipeline.render_report(conn, ENGAGEMENT)

    assert model.prompts == []  # rendering is free — no synthesis, no agents
    assert "ARTIFACT-9" in html  # every phase artifact made it in
    assert "<!doctype html>" in html.lower()


def test_render_report_picks_up_a_current_template_change(conn, model, monkeypatch):
    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)

    # A CSS/template fix applied after the engagement ran still shows up on
    # the next render: the HTML is never stored, it is always rebuilt.
    monkeypatch.setattr(
        pipeline,
        "render_consolidated_report",
        lambda **kw: "FRESH-TEMPLATE-" + kw["executive_summary"],
    )

    assert pipeline.render_report(conn, ENGAGEMENT).startswith("FRESH-TEMPLATE-")


def test_render_report_uses_the_latest_synthesis(conn, model):
    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)  # synthesis: ARTIFACT-10
    pipeline.regenerate_report(conn, ENGAGEMENT)  # synthesis: ARTIFACT-11

    html = pipeline.render_report(conn, ENGAGEMENT)

    assert "ARTIFACT-11" in html
    assert "ARTIFACT-10" not in html


def test_render_report_with_no_report_yet_is_a_lookup_error(conn, model):
    with pytest.raises(LookupError, match="No report"):
        pipeline.render_report(conn, ENGAGEMENT)


def test_render_report_refuses_a_report_with_no_stored_markdown(conn, model):
    # A row from before this column existed: html_content only, the shape
    # migrate.ts leaves a pre-existing report in. The caller (the report
    # route) is expected to fall back to that frozen html_content itself.
    conn.execute(
        "INSERT INTO reports (id, engagement_id, version, html_content)"
        " VALUES ('legacy', ?, 1, '<html>old</html>')",
        (ENGAGEMENT,),
    )

    with pytest.raises(LookupError, match="no stored"):
        pipeline.render_report(conn, ENGAGEMENT)


def test_extract_brief_unwraps_a_fenced_json_answer(monkeypatch):
    monkeypatch.setattr(
        pipeline,
        "generate_text",
        lambda **kw: GenerateResult(
            text='```json\n{"customerName": "Acme"}\n```', model="fake"
        ),
    )
    assert pipeline.extract_brief("intake")[0]["customerName"] == "Acme"


def test_a_truncated_brief_says_so_instead_of_failing_to_parse(monkeypatch):
    # The shape a reasoning model returns when thinking eats the budget: a 200,
    # an answer cut off mid-string, and a stop reason that says why.
    monkeypatch.setattr(
        pipeline,
        "generate_text",
        lambda **kw: GenerateResult(
            text='{\n  "customerName": "Acme",\n  "objective": "Reduce man',
            model="gemini-3.7-flash",
            truncated=True,
        ),
    )
    with pytest.raises(RuntimeError, match="cut off"):
        pipeline.extract_brief("intake")


# --- figures the engine calculates ----------------------------------------


def calls(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute("SELECT purpose FROM model_calls ORDER BY completed_at")]


def test_later_agents_read_the_calculated_tables_not_the_inputs(conn, model):
    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)

    for prompt in model.prompts[3:]:
        assert "fde-estimate" not in prompt and "fde-roi" not in prompt
        assert "| **Phase total** |" in prompt
        assert "**Hours released**" in prompt
    kinds = conn.execute("SELECT kind, run_id FROM calculations ORDER BY kind").fetchall()
    assert [k["kind"] for k in kinds] == ["estimate", "roi"]
    assert conn.execute(
        "SELECT agent_key FROM phase_runs WHERE id = ?", (kinds[1]["run_id"],)
    ).fetchone()[0] == "assessor"


def test_the_synthesis_is_billed_to_the_engagement(conn, model):
    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)
    assert calls(conn) == ["synthesis"]


def test_a_rejected_block_gets_one_correction(conn, model):
    model.bad_blocks = ["no block here"]
    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)

    assert calls(conn) == ["estimate-correction", "synthesis"]
    assert "has no ```json fde-estimate``` block" in model.prompts[2]
    assert status(conn) == "completed"


def test_a_block_rejected_twice_stops_the_run_where_it_can_resume(conn, model):
    model.bad_blocks = ["nothing", "still nothing"]
    with pytest.raises(ValueError):
        pipeline.run_engagement_pipeline(conn, ENGAGEMENT)

    # Both calls were billed, so both are on record.
    assert calls(conn) == ["estimate-correction", "capacity-planner-rejected"]
    assert status(conn) == "active"
    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)
    assert status(conn) == "completed"


def test_the_operators_assumptions_reach_the_agents_and_the_figures(conn, model):
    conn.execute("UPDATE engagements SET hourly_rate = 50, rate_currency = 'EUR', weekly_hours = 10")
    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)

    assert "EUR 50 per hour" in model.prompts[0]
    assert "10 billable hours per person per week" in model.prompts[3]
    # 600 items × 10 min = 100 h; half of them at 6 min leaves 30 h.
    assert "| Released hours at EUR 50 | EUR 1,800 | EUR 3,500 | EUR 4,500 |" in model.prompts[3]


def test_an_unset_rate_is_not_reported_as_missing_from_the_client():
    brief = pipeline._assumptions_brief(pipeline.calc.Assumptions())
    assert "not provided" not in brief.lower()
    assert "that figure stands" in brief
