"""The nine-agent pipeline.

Deliberately sequential: each agent reads every artifact produced before it,
which is the whole point of the roster order and the reason context grows from
about 1.5k tokens at the first agent to 39k at the ninth.

Every command that writes to an engagement holds it for its whole length (see
`_claimed`), so two of them never interleave on the same engagement.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import date

from . import calc, checks, staffing
from . import db as store
from .llm_client import GenerateResult, generate_text
from .render import PhaseReport, render_consolidated_report
from .roster import (
    CALCULATED_BY_ENGINE,
    AgentDefinition,
    agent_roster,
    calculation_inputs_prompt,
    extract_brief_prompt,
    master_synthesis_prompt,
)

log = logging.getLogger(__name__)

#: Output ceiling per agent artifact. Generous on purpose: Gemini 3.x bills its
#: internal reasoning against this same budget, and on a real engagement
#: reasoning ran to ~1.3k tokens while the visible artifact ran past 7.9k —
#: enough to clip a late-pipeline agent mid-sentence at the previous 8k ceiling.
AGENT_MAX_TOKENS = 24_000

#: The executive summary is a synthesis, not a full artifact — short by design.
SYNTHESIS_MAX_TOKENS = 8_000


def _client_text(engagement: dict[str, object]) -> str:
    """Everything the client said, for checking a quoted figure against."""
    fields = ("objective", "currentBaseline", "constraints", "rawIntake")
    return "\n".join(str(engagement.get(f) or "") for f in fields)


def _assumptions_brief(assumptions: calc.Assumptions) -> str:
    rate = (
        "not set by the engagement team. If the client's own text states it, that figure stands"
        if assumptions.hourly_rate is None
        else f"{assumptions.currency} {assumptions.hourly_rate:g} per hour"
    )
    # Never "not provided by the client" here: nobody has read the intake for it
    # yet, and agents told so discarded a rate the client had stated.
    currency = assumptions.currency
    if assumptions.hourly_rate is None:
        currency += ", unless the client states amounts in another"
    return f"""

## Engagement assumptions (set by the engagement team)

- Loaded labour cost: {rate}
- Currency for cost inputs: {currency}
- Delivery capacity: {assumptions.weekly_hours:g} billable hours per person per week
- Effort buffer: {assumptions.buffer_pct:g}%"""


def _engagement_brief(engagement: dict[str, object]) -> str:
    def field(name: str) -> str:
        return str(engagement.get(name) or "Not provided")

    summary = f"""## Engagement Brief

- Customer: {engagement.get("customerName")}
- Industry: {field("industry")}
- Company size: {field("companySize")}
- Stated objective: {engagement.get("objective")}
- Current baseline / pain: {field("currentBaseline")}
- Constraints: {field("constraints")}"""

    intake = str(engagement.get("rawIntake") or "").strip()
    raw = (
        "\n\n## Full Discovery Intake (verbatim client document — treat as the "
        "primary source of truth; the summary fields above are a condensed "
        f"excerpt of this document)\n\n{intake}"
        if intake
        else ""
    )

    return (
        f"{summary}{raw}\n\nWork strictly from the facts above. Where you need a "
        "fact that is not\nprovided, say so explicitly rather than inventing it."
    )


def _joined(phase_reports: list[PhaseReport]) -> str:
    return "\n\n---\n\n".join(
        f"### {p.phase_label} — {p.agent_name}\n\n{p.output}" for p in phase_reports
    )


@contextmanager
def _claimed(
    conn: sqlite3.Connection, engagement_id: str, *, on_success: str | None = None
) -> Iterator[None]:
    """Hold the engagement for the length of a command.

    Released on the way out whatever happens: to `on_success` when the command
    finished and one is given, otherwise back to the status it had before. A
    failed run therefore leaves the engagement resumable rather than stuck.
    """
    prior = store.claim_engagement(conn, engagement_id)
    try:
        yield
    except BaseException:
        store.release_engagement(conn, engagement_id, prior)
        raise
    store.release_engagement(conn, engagement_id, on_success or prior)


def _latest_outputs(
    conn: sqlite3.Connection, engagement_id: str
) -> dict[str, sqlite3.Row]:
    """The newest completed run per agent.

    A re-run or a repair leaves several rows per agent, and taking the first
    match would rebuild context from whichever attempt the database returned
    first — including the truncated one that prompted the repair.
    """
    latest: dict[str, sqlite3.Row] = {}
    for row in store.completed_runs(conn, engagement_id):  # oldest first
        latest[row["agent_key"]] = row
    return latest


def _stored(agent: AgentDefinition, row: sqlite3.Row) -> PhaseReport:
    return PhaseReport(
        agent_name=agent.name,
        phase_label=agent.phase_label,
        output=row["output_markdown"],
        started_at=row["started_at"],
        completed_at=row["completed_at"],
    )


def _run_agent(
    agent: AgentDefinition, brief: str, prior: list[PhaseReport]
) -> GenerateResult:
    context = (
        f"\n\n## Prior phase outputs in this engagement (for context)\n\n{_joined(prior)}"
        if prior
        else ""
    )

    result = generate_text(
        system=agent.system_prompt,
        prompt=f"{brief}{context}\n\nProduce your artifact now.",
        max_tokens=AGENT_MAX_TOKENS,
        artifact=True,
    )

    if result.truncated:
        log.warning(
            'Agent "%s" hit the %d-token output ceiling — its artifact is cut '
            "off mid-thought.",
            agent.key,
            AGENT_MAX_TOKENS,
        )

    return result


def _calculated(
    conn: sqlite3.Connection, engagement_id: str, kind: str, artifact: str
) -> tuple[str, calc.Calculation]:
    """Calculate an artifact's figures and write them into it.

    A block that cannot be calculated gets one correction: the model is asked
    for the block alone, with the reason, which costs far less than writing the
    artifact again. If that fails too the phase fails — a report with figures
    nobody calculated is what this exists to prevent, and the run resumes here.
    """
    engagement = store.get_engagement(conn, engagement_id)
    assumptions = store.get_assumptions(conn, engagement_id)
    client_text = _client_text(engagement)
    try:
        calculation = calc.calculate(kind, artifact, assumptions, client_text)
    except calc.CalcInputError as err:
        log.warning("engagement=%s %s inputs rejected: %s", engagement_id, kind, err)
        fix = generate_text(
            system=calculation_inputs_prompt(kind),
            prompt=(
                f"{_engagement_brief(engagement)}{_assumptions_brief(assumptions)}\n\n"
                f"## The artifact\n\n{artifact}\n\n## What is wrong with its block\n\n{err}\n\n"
                f"Reply with the corrected ```json fde-{kind} block and nothing else."
            ),
            max_tokens=AGENT_MAX_TOKENS,
        )
        store.record_model_call(
            conn, engagement_id=engagement_id, purpose=f"{kind}-correction", model=fix.model,
            prompt_tokens=fix.prompt_tokens, completion_tokens=fix.completion_tokens,
        )
        calculation = calc.calculate(kind, fix.text, assumptions, client_text)
    return calc.apply(artifact, calculation), calculation


def _run_agents(
    conn: sqlite3.Connection,
    engagement_id: str,
    brief: str,
    agents: Sequence[AgentDefinition],
    prior: list[PhaseReport],
) -> list[str]:
    """Run `agents` in order, appending each artifact to `prior` as context.

    `prior` is extended in place, so on return it holds the full chain the
    synthesis reads. Returns the keys of the agents that ran.
    """
    ran: list[str] = []
    for agent in agents:
        # Also the claim's heartbeat: updated_at moves at every agent start.
        store.set_engagement_phase(conn, engagement_id, agent.phase_key)
        run_id, started_at = store.start_phase_run(
            conn,
            engagement_id=engagement_id,
            phase_key=agent.phase_key,
            agent_key=agent.key,
            agent_name=agent.name,
            model=agent.model,
        )

        result = None
        try:
            result = _run_agent(agent, brief, prior)
            text, calculation = result.text, None
            if kind := CALCULATED_BY_ENGINE.get(agent.key):
                text, calculation = _calculated(conn, engagement_id, kind, text)
        except Exception as err:
            store.fail_phase_run(conn, run_id, str(err))
            if result:  # written and billed, then rejected
                store.record_model_call(
                    conn, engagement_id=engagement_id, purpose=f"{agent.key}-rejected",
                    model=result.model, prompt_tokens=result.prompt_tokens,
                    completion_tokens=result.completion_tokens,
                )
            raise

        completed_at = store.complete_phase_run(
            conn,
            run_id,
            model=result.model,
            output_markdown=text,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
        )
        if calculation:
            store.insert_calculation(
                conn, engagement_id=engagement_id, run_id=run_id, calculation=calculation
            )

        prior.append(
            PhaseReport(
                agent_name=agent.name,
                phase_label=agent.phase_label,
                output=text,
                started_at=started_at,
                completed_at=completed_at,
            )
        )
        ran.append(agent.key)
        log.info("engagement=%s completed %s", engagement_id, agent.key)
    return ran


def _synthesize(
    conn: sqlite3.Connection,
    engagement: dict[str, object],
    phase_reports: list[PhaseReport],
) -> str:
    """Master orchestrator, then a new report version — markdown only.

    The version is always the next one. It used to be passed in, and the
    pipeline passed a literal 1, so a second run of the same engagement stored
    a second "version 1" beside the first.

    No HTML is rendered here; `render_report` does that, on demand, from what
    this stores.
    """
    engagement_id = str(engagement["id"])
    version = store.next_report_version(conn, engagement_id)
    log.info("engagement=%s version=%d starting master synthesis", engagement_id, version)

    synthesis = generate_text(
        system=master_synthesis_prompt(),
        prompt=(
            f"{_engagement_brief(engagement)}\n\n## Completed phase reports\n\n"
            f"{_joined(phase_reports)}"
        ),
        max_tokens=SYNTHESIS_MAX_TOKENS,
    )
    store.record_model_call(
        conn, engagement_id=engagement_id, purpose="synthesis", model=synthesis.model,
        prompt_tokens=synthesis.prompt_tokens, completion_tokens=synthesis.completion_tokens,
    )

    if synthesis.truncated:
        log.warning(
            "Executive summary hit the %d-token ceiling and is cut off.",
            SYNTHESIS_MAX_TOKENS,
        )

    store.insert_report(
        conn,
        engagement_id=engagement_id,
        version=version,
        executive_summary_markdown=synthesis.text,
    )
    log.info("engagement=%s version=%d synthesis stored", engagement_id, version)
    return synthesis.text


def render_report(conn: sqlite3.Connection, engagement_id: str) -> str:
    """Render the latest report's HTML fresh, from stored artifacts. No model call.

    This is what makes a template or markdown-sanitiser fix apply to every
    report ever generated, not just the next one: the HTML was never the
    source of truth, the synthesis markdown and the phase artifacts are, and
    both are already paid for.

    Raises LookupError if there is no report yet, or if the latest one
    predates this column (see the `executive_summary_markdown` comment in
    schema.ts) — callers fall back to that report's frozen `html_content` in
    that case.
    """
    engagement = store.get_engagement(conn, engagement_id)
    report = store.latest_report(conn, engagement_id)
    if report is None:
        raise LookupError("No report generated yet.")
    if report["executive_summary_markdown"] is None:
        raise LookupError(
            "This report predates on-the-fly rendering and has no stored "
            "markdown to render from."
        )

    latest = _latest_outputs(conn, engagement_id)
    phase_reports = [
        _stored(agent, latest[agent.key])
        for agent in agent_roster()
        if agent.key in latest
    ]

    return render_consolidated_report(
        engagement=engagement,
        executive_summary=report["executive_summary_markdown"],
        phase_reports=phase_reports,
    )


def check_engagement(conn: sqlite3.Connection, engagement_id: str) -> dict:
    """Run every report check on what is stored. No model call, nothing written."""
    engagement = store.get_engagement(conn, engagement_id)
    latest = _latest_outputs(conn, engagement_id)
    sections = {a.name: latest[a.key]["output_markdown"] for a in agent_roster() if a.key in latest}
    report = store.latest_report(conn, engagement_id)
    if report and report["executive_summary_markdown"]:
        sections["Executive summary"] = report["executive_summary_markdown"]
    if not sections:
        raise LookupError("There is nothing to check yet.")

    # Only the calculation behind the artifact shown: a repair leaves older ones.
    roi = (
        store.get_calculation(conn, latest["assessor"]["id"]) if "assessor" in latest else None
    )
    findings = checks.check_report(
        sections,
        client_text=_client_text(engagement),
        hourly_rate=store.get_assumptions(conn, engagement_id).hourly_rate,
        roi=roi,
    )
    return checks.as_payload(findings, has_roi=roi is not None)


def staffing_plan(conn: sqlite3.Connection, today: date | None = None) -> dict:
    """Demand by role and week over every engagement. No model call."""
    engagements = []
    for row in store.staffing_rows(conn):
        planner = _latest_outputs(conn, row["id"]).get("capacity-planner")
        engagements.append({
            "id": row["id"], "name": row["customer_name"], "startDate": row["start_date"],
            "estimate": store.get_calculation(conn, planner["id"]) if planner else None,
        })
    return staffing.plan(engagements, store.role_capacity(conn), today or date.today())


def run_engagement_pipeline(
    conn: sqlite3.Connection, engagement_id: str
) -> str:
    """Take the pipeline to the end, then synthesize and store the report.

    Starts at the first agent with no completed artifact and reuses the ones
    before it. On a fresh engagement that is the first agent, so this is the
    full run. After a failure — a timeout at the sixth agent, say — it is the
    sixth, and the five artifacts already paid for are not paid for again.

    To redo agents that did complete, use `repair_phase`: it re-runs from the
    agent you name regardless of what is stored.
    """
    engagement = store.get_engagement(conn, engagement_id)
    roster = agent_roster()

    with _claimed(conn, engagement_id, on_success="completed"):
        latest = _latest_outputs(conn, engagement_id)
        start = next(
            (i for i, a in enumerate(roster) if a.key not in latest), len(roster)
        )
        if start:
            log.info(
                "engagement=%s resuming at %s, reusing %d stored artifacts",
                engagement_id,
                roster[start].key if start < len(roster) else "synthesis",
                start,
            )

        prior = [_stored(a, latest[a.key]) for a in roster[:start]]
        brief = _engagement_brief(engagement) + _assumptions_brief(
            store.get_assumptions(conn, engagement_id)
        )
        _run_agents(conn, engagement_id, brief, roster[start:], prior)
        summary = _synthesize(conn, engagement, prior)

    return summary


def regenerate_report(conn: sqlite3.Connection, engagement_id: str) -> str:
    """Re-synthesize and re-render from artifacts already paid for.

    Useful after fixing the report template or a stored phase output. Costs one
    synthesis call rather than a full pipeline run.
    """
    engagement = store.get_engagement(conn, engagement_id)

    with _claimed(conn, engagement_id):
        latest = _latest_outputs(conn, engagement_id)
        phase_reports: list[PhaseReport] = []
        for agent in agent_roster():
            if agent.key not in latest:
                raise LookupError(f"Missing completed output for agent {agent.key}")
            phase_reports.append(_stored(agent, latest[agent.key]))

        return _synthesize(conn, engagement, phase_reports)


#: The brief itself is six short fields, a few hundred tokens. The ceiling is
#: far above that because Gemini 3.x bills its reasoning against the same
#: budget: at 1,000 it reasoned through most of it and the JSON came back cut
#: off mid-string — a 200 from the provider, so nothing fell back to Haiku.
EXTRACT_BRIEF_MAX_TOKENS = 8_000

_FENCE = re.compile(r"^```(?:json)?\s*([\s\S]*?)\s*```$")


def extract_brief(raw_intake: str) -> tuple[dict[str, str], GenerateResult]:
    """Turn a client's discovery document into the six intake fields.

    Asked for JSON and usually given JSON, but models wrap it in a fence often
    enough that unwrapping is cheaper than insisting. The call itself comes back
    too: there is no engagement yet to charge it to, so the caller records it.
    """
    if not raw_intake.strip():
        raise ValueError("rawIntake is required.")

    result = generate_text(
        system=extract_brief_prompt(),
        prompt=raw_intake,
        max_tokens=EXTRACT_BRIEF_MAX_TOKENS,
    )

    # An artifact cut short is still worth storing; half a JSON object is not.
    # Say so plainly instead of surfacing the parser's complaint about a string
    # it was never given the end of.
    if result.truncated:
        raise RuntimeError(
            f"The brief extraction was cut off at the {EXTRACT_BRIEF_MAX_TOKENS}-token "
            f"ceiling ({result.model}). Try again, or fill the fields by hand."
        )

    text = result.text.strip()
    if fenced := _FENCE.match(text):
        text = fenced.group(1)

    return json.loads(text), result


def repair_phase(
    conn: sqlite3.Connection, engagement_id: str, from_agent_key: str
) -> list[str]:
    """Re-run one agent and everything downstream of it.

    Downstream matters: a later agent consumed the bad artifact as context, so
    repairing only the agent that failed leaves eight artifacts quoting text
    that no longer exists. Returns the agent keys that were re-run.

    The report is not re-rendered here — that is regenerate-report's job, and
    keeping them apart means a repair can be inspected before it is published.
    """
    roster = agent_roster()
    keys = [a.key for a in roster]
    if from_agent_key not in keys:
        raise LookupError(f"Unknown agent: {from_agent_key}. One of: {', '.join(keys)}")

    engagement = store.get_engagement(conn, engagement_id)
    start = keys.index(from_agent_key)

    with _claimed(conn, engagement_id):
        # Everything before the repair point is context and is reused as stored.
        latest = _latest_outputs(conn, engagement_id)
        prior: list[PhaseReport] = []
        for agent in roster[:start]:
            if agent.key not in latest:
                raise LookupError(
                    f"Missing completed output for upstream agent {agent.key}"
                )
            prior.append(_stored(agent, latest[agent.key]))

        brief = _engagement_brief(engagement) + _assumptions_brief(
            store.get_assumptions(conn, engagement_id)
        )
        return _run_agents(conn, engagement_id, brief, roster[start:], prior)
