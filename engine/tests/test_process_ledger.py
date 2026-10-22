"""The Process Ledger is lifted from the intake and rendered without a model call."""

from __future__ import annotations

import json

from fde_engine.process_ledger import extract_ledgers, render_ledger_section
from fde_engine.render import render_consolidated_report

LEDGER = {
    "version": 1,
    "process": "Proposta <comercial>",
    "before": {
        "steps": 4,
        "humanSteps": 4,
        "minutesPerRun": {"value": 20, "confidence": "Observed", "basis": "average captured run duration"},
        "runsPerMonth": {"value": 30, "confidence": "Calculated", "basis": "10 runs over 10 captured day(s), scaled to 30"},
        "humanHoursPerMonth": {"value": 10, "confidence": "Calculated", "basis": "minutes per run × runs per month"},
    },
    "after": {
        "steps": 4,
        "agentSteps": 3,
        "humanApprovalSteps": 1,
        "humanSteps": 0,
        "undecidedSteps": 0,
        "humanMinutesPerRun": {"value": 5, "confidence": "Estimated", "basis": "today's observed time of the steps that stay human"},
        "humanHoursPerMonth": {"value": 2.5, "confidence": "Estimated", "basis": "x"},
        "modelCostPerRunUsd": {"value": None, "confidence": "Observed", "basis": "no settled execution yet"},
        "modelCostPerMonthUsd": {"value": None, "confidence": "Calculated", "basis": "x"},
        "settledExecutions": 0,
        "successRatePct": None,
    },
}


def intake(*blocks: str) -> str:
    return "Client notes.\n\n# MANIFEST Process Evidence\n\n" + "\n\n".join(
        f"```json manifest-ledger\n{b}\n```" for b in blocks
    )


def test_no_ledger_renders_nothing():
    assert render_ledger_section("plain discovery notes") == ""
    assert render_ledger_section(None) == ""


def test_extracts_every_valid_block():
    ledgers, unreadable = extract_ledgers(intake(json.dumps(LEDGER), json.dumps(LEDGER)))
    assert len(ledgers) == 2 and unreadable == 0


def test_unreadable_blocks_are_counted_not_dropped_silently():
    ledgers, unreadable = extract_ledgers(intake("{not json", json.dumps({**LEDGER, "version": 2}), json.dumps(LEDGER)))
    assert len(ledgers) == 1 and unreadable == 2
    assert "2 ledger block(s)" in render_ledger_section(intake("{not json", json.dumps({**LEDGER, "version": 2})))


def test_figures_render_verbatim_with_confidence_labels():
    out = render_ledger_section(intake(json.dumps(LEDGER)))
    assert "10 h <em>(Calculated)</em>" in out
    assert "2.5 h <em>(Estimated)</em>" in out
    assert "n/a <em>(Observed)</em>" in out  # model cost not invented before any run
    assert "3 agent · 1 human approval · 0 human · 0 undecided" in out


def test_values_from_the_intake_are_escaped():
    out = render_ledger_section(intake(json.dumps(LEDGER)))
    assert "<comercial>" not in out
    assert "&lt;comercial&gt;" in out


def test_report_places_the_ledger_after_the_executive_summary():
    engagement = {"customerName": "Acme", "objective": "Faster proposals", "rawIntake": intake(json.dumps(LEDGER))}
    page = render_consolidated_report(engagement=engagement, executive_summary="Summary.", phase_reports=[])
    assert page.index("Executive Summary") < page.index('id="process-ledger"') < page.index("Pipeline Contents")


def test_report_without_evidence_is_unchanged_in_shape():
    engagement = {"customerName": "Acme", "objective": "x", "rawIntake": "notes"}
    page = render_consolidated_report(engagement=engagement, executive_summary="Summary.", phase_reports=[])
    assert 'id="process-ledger"' not in page


def test_cli_ledger_preview_reads_evidence_on_stdin(monkeypatch, capsys):
    import io

    from fde_engine import cli

    monkeypatch.setattr("sys.stdin", io.StringIO(intake(json.dumps(LEDGER), "{bad")))
    assert cli.main(["ledger-preview"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] and len(payload["ledgers"]) == 1 and payload["unreadable"] == 1
    assert 'id="process-ledger"' in payload["html"]


def test_agent_run_fields_render_when_present():
    ledger = json.loads(json.dumps(LEDGER))
    ledger["after"].update(
        executionSource="agent-runs",
        settledExecutions=24,
        successRatePct=100,
        escalationRatePct=4,
        cycleMinutesPerRun={"value": 81.1, "confidence": "Observed", "basis": "start to finish over 24 agent run(s)"},
    )
    out = render_ledger_section(intake(json.dumps(ledger)))
    assert "24 agent run(s) (100% succeeded), 4% escalated to a person" in out
    assert "81.1 min <em>(Observed)</em>" in out


def test_older_ledgers_without_agent_fields_still_render():
    out = render_ledger_section(intake(json.dumps(LEDGER)))
    assert "Cycle time per run" in out and "0 execution(s)" in out


def test_approval_governance_rows_render():
    ledger = json.loads(json.dumps(LEDGER))
    ledger["after"].update(
        approvalWaitMinutes={"value": 73.6, "confidence": "Observed", "basis": "request to decision, recorded by MANIFEST"},
        approvalViolationRuns=0,
    )
    out = render_ledger_section(intake(json.dumps(ledger)))
    assert "73.6 min <em>(Observed)</em>" in out
    assert "Runs past an unapproved step | — | 0" not in out  # rendered as a table, not raw markdown
    assert "Runs past an unapproved step" in out
