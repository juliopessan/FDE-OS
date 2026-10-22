"""The Process Ledger section of the Enterprise Report.

When the intake carries MANIFEST process evidence, it includes a fenced
```json manifest-ledger``` block: the before/after of the process in steps,
human hours and metered model cost, each figure with its confidence label.
This module lifts those blocks out of the intake and renders them verbatim.

No model call, on purpose. The ledger is the one table in the report a sponsor
will check against their own numbers, so it must say exactly what was measured
and nothing an agent paraphrased, rounded or "improved". A block that does not
parse is reported as unreadable rather than silently dropped.

See docs/integrations/process-to-agent-loop.md.
"""

from __future__ import annotations

import html
import json
import re

from .markdown import markdown_to_html

_BLOCK = re.compile(r"```json manifest-ledger\s*\n(.*?)\n```", re.DOTALL)
SUPPORTED_VERSION = 1


def extract_ledgers(raw_intake: str | None) -> tuple[list[dict], int]:
    """Return (ledgers, unreadable_count) for every ledger block in the intake."""
    ledgers: list[dict] = []
    unreadable = 0
    for match in _BLOCK.finditer(raw_intake or ""):
        try:
            ledger = json.loads(match.group(1))
        except json.JSONDecodeError:
            unreadable += 1
            continue
        if not isinstance(ledger, dict) or ledger.get("version") != SUPPORTED_VERSION:
            unreadable += 1
            continue
        try:
            ledger["before"]["steps"], ledger["after"]["agentSteps"]
        except (KeyError, TypeError):
            unreadable += 1
            continue
        ledgers.append(ledger)
    return ledgers, unreadable


def _text(value: object) -> str:
    """Escape for a markdown table cell inside HTML-enabled markdown."""
    return html.escape(str(value)).replace("|", "&#124;").replace("\n", " ")


def _figure(fig: dict | None, unit: str = "") -> str:
    if not isinstance(fig, dict):
        return "n/a"
    label = _text(fig.get("confidence", "?"))
    value = fig.get("value")
    if value is None:
        return f"n/a <em>({label})</em>"
    return f"{_text(value)}{unit} <em>({label})</em>"


def _ledger_markdown(ledger: dict) -> str:
    before, after = ledger["before"], ledger["after"]
    success = after.get("successRatePct")
    escalation = after.get("escalationRatePct")
    source = "agent run(s)" if after.get("executionSource") == "agent-runs" else "execution(s)"
    settled = (
        f"{_text(after.get('settledExecutions', 0))} {source}"
        + (f" ({_text(success)}% succeeded)" if success is not None else "")
        + (f", {_text(escalation)}% escalated to a person" if escalation is not None else "")
    )
    rows = [
        "| | Before | After |",
        "|---|---|---|",
        f"| Steps | {_text(before['steps'])}, all human | "
        f"{_text(after['agentSteps'])} agent · {_text(after.get('humanApprovalSteps', 0))} human approval · "
        f"{_text(after.get('humanSteps', 0))} human · {_text(after.get('undecidedSteps', 0))} undecided |",
        f"| Human time per run | {_figure(before.get('minutesPerRun'), ' min')} | {_figure(after.get('humanMinutesPerRun'), ' min')} |",
        f"| Runs per month | {_figure(before.get('runsPerMonth'))} | same |",
        f"| Human hours per month | {_figure(before.get('humanHoursPerMonth'), ' h')} | {_figure(after.get('humanHoursPerMonth'), ' h')} |",
        f"| Model cost per run | — | {_figure(after.get('modelCostPerRunUsd'), ' USD')} |",
        f"| Model cost per month | — | {_figure(after.get('modelCostPerMonthUsd'), ' USD')} |",
        f"| Approval wait | — | {_figure(after.get('approvalWaitMinutes'), ' min')} |",
        f"| Runs past an unapproved step | — | {_text(after['approvalViolationRuns']) if after.get('approvalViolationRuns') is not None else 'n/a'} |",
        f"| Cycle time per run | {_figure(before.get('minutesPerRun'), ' min')} | {_figure(after.get('cycleMinutesPerRun'), ' min')} |",
        f"| Settled executions | — | {settled} |",
    ]
    bases = [
        ("Runs per month", before.get("runsPerMonth")),
        ("Human time after", after.get("humanMinutesPerRun")),
        ("Model cost", after.get("modelCostPerRunUsd")),
        ("Cycle time after", after.get("cycleMinutesPerRun")),
        ("Approval wait", after.get("approvalWaitMinutes")),
    ]
    notes = [
        f"- {name}: {_text(fig['basis'])}"
        for name, fig in bases
        if isinstance(fig, dict) and fig.get("basis")
    ]
    title = f"### {_text(ledger.get('process', 'Process'))}"
    return "\n".join([title, "", *rows, "", *notes])


def render_ledger_section(raw_intake: str | None) -> str:
    """HTML for the report, or an empty string when the intake has no ledger."""
    ledgers, unreadable = extract_ledgers(raw_intake)
    if not ledgers and not unreadable:
        return ""

    parts = [_ledger_markdown(ledger) for ledger in ledgers]
    if unreadable:
        parts.append(
            f"> {unreadable} ledger block(s) in the intake could not be read and "
            "are not shown. Re-export the evidence from MANIFEST."
        )
    body = markdown_to_html("\n\n".join(parts))
    return f"""
    <div class="exec-summary" id="process-ledger">
      <div class="eyebrow">Process Ledger — measured by MANIFEST, rendered verbatim</div>
      <div class="prose">{body}
        <p>Labels follow value realization: <em>Observed</em> is measured, <em>Calculated</em> is arithmetic on measured figures, <em>Estimated</em> rests on the stated basis. Loaded hourly cost is not part of the evidence and is left to the ROI in the assessment phase.</p>
      </div>
    </div>"""
