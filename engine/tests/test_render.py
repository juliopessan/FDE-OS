"""The Enterprise Report as the client receives it.

The HTML is rendered from stored artifacts with no model call, so these tests
need no fake: they feed the renderer the nine roster agents with fixed text and
a fixed clock, and check the properties the client relies on.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from fde_engine.render import PhaseReport, render_consolidated_report
from fde_engine.roster import agent_roster

ENGAGEMENT = {
    "customerName": "Acme",
    "objective": "Automate invoice triage",
    "industry": "Logistics",
    "companySize": "200-500",
}
NOW = datetime(2026, 8, 21, 10, 16, tzinfo=timezone.utc)
SECTION = re.compile(r'<section class="phase-section"')


def _phases(overrides: dict[str, str] | None = None) -> list[PhaseReport]:
    overrides = overrides or {}
    return [
        PhaseReport(
            agent_name=a.name,
            phase_label=a.phase_label,
            output=overrides.get(a.key, f"## {a.name}\n\nArtifact of {a.key}."),
            started_at="2026-08-21 09:00:00",
            completed_at="2026-08-21 09:01:30",
        )
        for a in agent_roster()
    ]


def _render(phases: list[PhaseReport]) -> str:
    return render_consolidated_report(
        engagement=ENGAGEMENT,
        executive_summary="## Summary\n\nOne paragraph for the sponsor.",
        phase_reports=phases,
        now=NOW,
    )


def test_rendering_the_same_artifacts_twice_gives_the_same_html():
    first = _render(_phases())
    second = _render(_phases())

    assert first == second


def test_changing_an_artifact_changes_the_html():
    # The comparison above is only meaningful if the HTML really depends on the
    # artifacts; this proves a one-agent edit reaches the output.
    key = agent_roster()[3].key
    base = _render(_phases())
    edited = _render(_phases({key: "## Edited\n\nA different artifact."}))

    assert base != edited


def test_one_section_per_completed_phase():
    phases = _phases()
    html = _render(phases)

    # Nine roster agents, nine completed phases, nine sections. A missing or
    # duplicated section is a report the client would notice before we do.
    assert len(agent_roster()) == 9
    assert len(SECTION.findall(html)) == len(phases) == 9
