"""The arithmetic of the report: effort estimates and ROI scenarios.

Agents propose inputs; this module computes. An agent ends its estimate in a
fenced ```json fde-estimate``` or ```json fde-roi``` block holding only what it
judged — three-point hours, automation shares, handling times — and the engine
replaces that block with tables calculated here, before the artifact is stored.
Every later agent, and the sponsor, reads the calculated figures.

Two problems made this necessary, both measured on stored engagements. The
arithmetic drifted: twelve tasks with a wrong PERT value and a phase total 13 h
above the sum of its own rows. And the inputs were invented: the same client,
who never gave a labour rate, was assessed at $30, $32 and $35 an hour, and
the annual benefit moved from $660k to $1.03M between runs. So a figure counts
as the client's only when the agent quotes the client saying it and the quote
is really there; anything else is labelled an assumption, and without a labour
rate there is no single money figure at all.

Pure functions, no I/O: the pipeline does the storing.
"""

from __future__ import annotations

import html
import json
import math
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

#: Billable hours one FDE delivers in a week, net of workshops and admin.
DEFAULT_WEEKLY_HOURS = 25.0
#: The method requires 15–20% on top of the expected effort; the default is the
#: cautious end.
DEFAULT_BUFFER_PCT = 20.0
#: A phase longer than this for one person needs reinforcement.
MAX_SOLO_PHASE_WEEKS = 3.0
#: The method's ceiling for one task, about two days. Above it, break it down.
MAX_TASK_HOURS = 16.0
#: Shown when nobody has given a labour rate: what the released hours would be
#: worth at each, so the sponsor can find their own row.
ILLUSTRATIVE_RATES = (20, 30, 40, 50)

ROLES = {
    "fde": "Forward Deployed Engineer",
    "integration": "Integration developer",
    "data": "Data engineer",
    "security": "Security and compliance",
}
SCENARIOS = ("conservative", "expected", "optimistic")

_TOKEN = re.compile(r"\{\{\s*([a-z_.]+)\s*\}\}")
_NUMBER = re.compile(r"\d[\d.,]*\d|\d")
_PER_HOUR = re.compile(r"hour|/\s*h\b|\bhr\b|hora", re.IGNORECASE)


class CalcInputError(ValueError):
    """The agent's inputs cannot be calculated. The message says what to fix."""


@dataclass(frozen=True)
class Assumptions:
    """What the operator set for this engagement. None means not provided."""

    hourly_rate: float | None = None
    currency: str = "USD"
    weekly_hours: float = DEFAULT_WEEKLY_HOURS
    buffer_pct: float = DEFAULT_BUFFER_PCT


@dataclass(frozen=True)
class Calculation:
    kind: str
    inputs: dict
    results: dict
    markdown: str
    #: Values an agent may cite in its prose as {{name}}.
    tokens: dict[str, str]


# --- rounding and formatting ---------------------------------------------


def _round(value: float, places: int = 1) -> float:
    """Half-up, as a reader rounds — Python's round() takes 0.25 to 0.2."""
    step = Decimal(1).scaleb(-places)
    return float(Decimal(str(value)).quantize(step, ROUND_HALF_UP))


def _h(value: float) -> str:
    return f"{value:,.1f}"


def _money(value: float, currency: str) -> str:
    sign = "-" if value < 0 else ""
    return f"{sign}{currency} {abs(value):,.0f}"


def _plain(value: float) -> str:
    return f"{value:,.4f}".rstrip("0").rstrip(".")


def _cell(value: object) -> str:
    return (
        html.escape(str(value), quote=False).replace("|", "&#124;").replace("\n", " ").strip()
    )


# --- reading inputs -------------------------------------------------------


def _number(
    source: dict, key: str, where: str, *, low: float = 0.0, high: float = math.inf
) -> float:
    value = source.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CalcInputError(f"{where}.{key} must be a number, got {value!r}.")
    if not math.isfinite(value) or not low <= value <= high:
        raise CalcInputError(f"{where}.{key} must be between {low} and {high}, got {value}.")
    return float(value)


def _object(value: object, where: str) -> dict:
    if not isinstance(value, dict):
        raise CalcInputError(f"{where} must be an object.")
    return value


def _written_number(token: str) -> float | None:
    """Read a number as written: 12,000 and 12.000 are 12000, 12,5 is 12.5.

    Exactly three digits after every separator means thousands. Otherwise the
    last separator is the decimal point.
    """
    if re.fullmatch(r"[1-9]\d{0,2}([.,])\d{3}(\1\d{3})*", token):
        return float(re.sub(r"[.,]", "", token))
    whole, _, fraction = token.replace(",", ".").rpartition(".")
    try:
        return float(f"{whole.replace('.', '')}.{fraction}" if whole else fraction)
    except ValueError:
        return None


def is_quoted(value: float, quote: object, source_text: str) -> bool:
    """True when `quote` is really in the client's text and states `value`."""
    if not isinstance(quote, str) or not quote.strip():
        return False
    squash = lambda s: re.sub(r"\s+", " ", s).strip().lower()  # noqa: E731
    if squash(quote) not in squash(source_text):
        return False
    readings = (_written_number(token) for token in _NUMBER.findall(quote))
    return any(r is not None and math.isclose(value, r) for r in readings)


def _sourced(field: object, where: str, source_text: str, **bounds: float) -> tuple[float, bool, str]:
    """Read {"value", "quote"|"basis"} → (value, stated by the client?, note)."""
    field = _object(field, where)
    value = _number(field, "value", where, **bounds)
    stated = is_quoted(value, field.get("quote"), source_text)
    note = field["quote"] if stated else field.get("basis") or "No basis given"
    return value, stated, str(note)


# --- effort ---------------------------------------------------------------


def calculate_estimate(inputs: dict, assumptions: Assumptions) -> Calculation:
    """PERT per task, then phase, role and calendar totals.

    Totals add the rounded values the table shows, so a reader who adds up the
    column gets the printed total.
    """
    phases = inputs.get("phases")
    if not isinstance(phases, list) or not phases:
        raise CalcInputError("phases must be a non-empty list.")

    out: list[str] = []
    summary: list[dict] = []
    by_role = dict.fromkeys(ROLES, 0.0)
    oversized: list[str] = []
    factor = 1 + assumptions.buffer_pct / 100

    for p, phase in enumerate(phases):
        where = f"phases[{p}]"
        phase = _object(phase, where)
        name = str(phase.get("name") or "").strip()
        if not name:
            raise CalcInputError(f"{where}.name is required.")
        tasks = phase.get("tasks")
        if not isinstance(tasks, list) or not tasks:
            raise CalcInputError(f"{where}.tasks must be a non-empty list.")

        rows, expected_sum, variance = [], 0.0, 0.0
        role_hours = dict.fromkeys(ROLES, 0.0)
        for t, task in enumerate(tasks):
            at = f"{where}.tasks[{t}]"
            task = _object(task, at)
            title = str(task.get("task") or "").strip()
            role = task.get("role")
            if not title:
                raise CalcInputError(f"{at}.task is required.")
            if role not in ROLES:
                raise CalcInputError(f"{at}.role must be one of {', '.join(ROLES)}, got {role!r}.")
            o = _number(task, "optimistic", at)
            m = _number(task, "mostLikely", at)
            w = _number(task, "pessimistic", at)
            if not o <= m <= w or w == 0:
                raise CalcInputError(
                    f"{at} ({title}) needs optimistic ≤ mostLikely ≤ pessimistic, got {o}, {m}, {w}."
                )
            expected, sd = _round((o + 4 * m + w) / 6), (w - o) / 6
            expected_sum += expected
            variance += sd**2
            role_hours[role] += expected
            if m > MAX_TASK_HOURS:
                oversized.append(title)
            rows.append(
                f"| {_cell(title)} | {ROLES[role]} | {_h(o)} | {_h(m)} | {_h(w)} "
                f"| {_h(expected)} | {_h(_round(sd))} | {_cell(task.get('basis') or 'Not stated')} |"
            )

        expected_sum = _round(expected_sum)
        buffered = _round(expected_sum * factor)
        phase_sd = _round(math.sqrt(variance))
        solo_weeks = _round(buffered / assumptions.weekly_hours)
        # One person per role, working in parallel: the busiest role sets the pace.
        team_weeks = _round(max(role_hours.values()) * factor / assumptions.weekly_hours)
        for role, hours in role_hours.items():
            by_role[role] = _round(by_role[role] + hours)
        summary.append(
            {
                "phase": name, "expectedHours": expected_sum, "standardDeviation": phase_sd,
                "bufferedHours": buffered, "soloWeeks": solo_weeks, "teamWeeks": team_weeks,
                "hoursByRole": {k: _round(v) for k, v in role_hours.items() if v},
                "needsReinforcement": buffered / assumptions.weekly_hours > MAX_SOLO_PHASE_WEEKS,
            }
        )
        out += [
            f"### {_cell(name)}", "",
            "| Task | Role | Optimistic (h) | Most likely (h) | Pessimistic (h) | PERT expected (h) | Std dev (h) | Basis |",
            "|---|---|---|---|---|---|---|---|", *rows,
            f"| **Phase total** |  |  |  |  | **{_h(expected_sum)}** | **{_h(phase_sd)}** |  |", "",
        ]

    total = _round(sum(s["expectedHours"] for s in summary))
    buffered = _round(sum(s["bufferedHours"] for s in summary))
    solo = _round(sum(s["soloWeeks"] for s in summary))
    team = _round(sum(s["teamWeeks"] for s in summary))
    long_phases = [s["phase"] for s in summary if s["needsReinforcement"]]
    roles = {k: v for k, v in by_role.items() if v}
    specialists = [ROLES[k].lower() for k in roles if k != "fde"]

    if not long_phases:
        verdict = "Solo delivery holds: no phase exceeds three weeks for one engineer."
    else:
        who = f" The plan carries {', '.join(specialists)} hours." if specialists else ""
        verdict = f"Reinforcement is required in {', '.join(long_phases)}: more than three weeks of solo work.{who}"

    buffer = _plain(assumptions.buffer_pct)
    out += [
        "### Capacity roll-up", "",
        f"| Phase | Expected (h) | With {buffer}% buffer (h) | Solo (weeks) | One person per role (weeks) |",
        "|---|---|---|---|---|",
        *(
            f"| {_cell(s['phase'])} | {_h(s['expectedHours'])} | {_h(s['bufferedHours'])} "
            f"| {_h(s['soloWeeks'])} | {_h(s['teamWeeks'])} |"
            for s in summary
        ),
        f"| **Total** | **{_h(total)}** | **{_h(buffered)}** | **{_h(solo)}** | **{_h(team)}** |",
        "", "### Effort by role", "",
        f"| Role | Expected (h) | With {buffer}% buffer (h) |", "|---|---|---|",
        *(f"| {ROLES[k]} | {_h(v)} | {_h(_round(v * factor))} |" for k, v in roles.items()),
        "", f"**{_cell(verdict)}**", "",
        f"Calculated from the three-point estimates above: expected = (optimistic + 4 × most likely + "
        f"pessimistic) / 6, a {buffer}% buffer, and {_plain(assumptions.weekly_hours)} billable hours "
        "per person per week. The one-person-per-role column assumes the roles work in parallel, so it "
        "is the shortest schedule, not a commitment.",
    ]
    if oversized:
        out += ["", f"Tasks above {_plain(MAX_TASK_HOURS)} hours, to break down before committing: "
                + "; ".join(_cell(t) for t in oversized) + "."]

    return Calculation(
        kind="estimate", inputs=inputs,
        results={
            "phases": summary, "totalExpectedHours": total, "totalBufferedHours": buffered,
            "soloWeeks": solo, "teamWeeks": team, "hoursByRole": roles, "verdict": verdict,
            "weeklyHours": assumptions.weekly_hours, "bufferPct": assumptions.buffer_pct,
            "oversizedTasks": oversized,
        },
        markdown="\n".join(out),
        tokens={
            "estimate.headline": (
                f"{_h(total)} expected hours, {_h(buffered)} with a {buffer}% buffer, or {_h(solo)} "
                f"weeks for one engineer at {_plain(assumptions.weekly_hours)} hours per week"
            ),
            "estimate.expected_hours": _h(total), "estimate.buffered_hours": _h(buffered),
            "estimate.solo_weeks": _h(solo), "estimate.team_weeks": _h(team),
            "estimate.verdict": verdict,
        },
    )


# --- ROI ------------------------------------------------------------------


def _hours_after(volume: float, share: float, auto_min: float, exception_min: float) -> float:
    return volume * (share * auto_min + (1 - share) * exception_min) / 60


def calculate_roi(inputs: dict, assumptions: Assumptions, source_text: str) -> Calculation:
    """Three scenarios of released hours, and money only when there is a rate."""
    volume, volume_stated, volume_note = _sourced(
        inputs.get("volumePerMonth"), "volumePerMonth", source_text, low=1
    )
    minutes, minutes_stated, minutes_note = _sourced(
        inputs.get("minutesPerItem"), "minutesPerItem", source_text, low=0.01
    )
    per_item = _number(inputs, "costPerItem", "inputs")
    fixed = _number(inputs, "fixedMonthlyCost", "inputs")
    unit = _cell(inputs.get("unit") or "items")

    scenarios_in = _object(inputs.get("scenarios"), "scenarios")
    raw: dict[str, tuple[float, float, float]] = {}
    for name in SCENARIOS:
        where = f"scenarios.{name}"
        s = _object(scenarios_in.get(name), where)
        raw[name] = (
            _number(s, "autonomousShare", where, high=1),
            _number(s, "minutesPerAutonomousItem", where),
            _number(s, "minutesPerException", where),
        )

    # The labour rate: the operator's, else the client's own words, else none.
    currency = assumptions.currency
    rate, rate_source = assumptions.hourly_rate, "Set by the engagement team"
    if not isinstance(inputs.get("hourlyRate"), (dict, type(None))):
        raise CalcInputError('inputs.hourlyRate must be null or {"value", "quote"}.')
    if rate is None and isinstance(inputs.get("hourlyRate"), dict):
        claimed, stated, note = _sourced(inputs["hourlyRate"], "hourlyRate", source_text)
        if stated and _PER_HOUR.search(note):
            rate, rate_source = claimed, f"Client stated: “{_cell(note)}”"
            code = str(inputs.get("currency") or "").upper()
            currency = code if re.fullmatch(r"[A-Z]{3}", code) else currency

    baseline = _round(volume * minutes / 60)
    operating = _round(volume * per_item + fixed, 0)
    results: dict[str, dict] = {}
    for name, (share, auto_min, exception_min) in raw.items():
        after = _round(_hours_after(volume, share, auto_min, exception_min))
        released = _round(baseline - after)
        row = {
            "autonomousShare": share, "minutesPerAutonomousItem": auto_min,
            "minutesPerException": exception_min, "hoursAfter": after,
            "hoursReleased": released, "reductionPct": _round(released / baseline * 100),
        }
        if rate is not None:
            gross = _round(released * rate, 0)
            row |= {"grossMonthly": gross, "netMonthly": gross - operating,
                    "netAnnual": (gross - operating) * 12}
        results[name] = row
    released = [results[n]["hoursReleased"] for n in SCENARIOS]
    if released != sorted(released):
        raise CalcInputError(
            "scenarios must release more hours from conservative to expected to optimistic, "
            f"got {', '.join(_h(r) for r in released)}."
        )
    expected = results["expected"]

    def line(label: str, show) -> str:  # noqa: ANN001
        return f"| {label} | " + " | ".join(show(results[n]) for n in SCENARIOS) + " |"

    origin = lambda stated, note: (  # noqa: E731
        f"Client stated: “{_cell(note)}”" if stated else f"Assumption: {_cell(note)}"
    )
    out = [
        "### Inputs", "", "| Input | Value | Source |", "|---|---|---|",
        f"| Volume per month | {_plain(volume)} {unit} | {origin(volume_stated, volume_note)} |",
        f"| Handling time today | {_plain(minutes)} minutes | {origin(minutes_stated, minutes_note)} |",
        f"| Run cost per item | {currency} {_plain(per_item)} | Assumption: {_cell(inputs.get('costBasis') or 'No basis given')} |",
        f"| Fixed infrastructure per month | {_money(fixed, currency)} | Assumption: {_cell(inputs.get('costBasis') or 'No basis given')} |",
        f"| Loaded cost of one hour | {f'{currency} {_plain(rate)}' if rate is not None else 'Not provided'} "
        f"| {rate_source if rate is not None else 'Required from the client before any saving is quoted'} |",
        "", "### Released capacity", "",
        "| Per month | Conservative | Expected | Optimistic |", "|---|---|---|---|",
        line("Handled without a person", lambda r: f"{_plain(_round(r['autonomousShare'] * 100))}%"),
        line("Human time on those items", lambda r: f"{_plain(r['minutesPerAutonomousItem'])} min"),
        line("Human time on exceptions", lambda r: f"{_plain(r['minutesPerException'])} min"),
        line("Hours today", lambda r: _h(baseline)),
        line("Hours after automation", lambda r: _h(r["hoursAfter"])),
        line("**Hours released**", lambda r: f"**{_h(r['hoursReleased'])}**"),
        line("**Reduction**", lambda r: f"**{_plain(r['reductionPct'])}%**"),
        "",
    ]

    if rate is not None:
        out += [
            "### Value of the released capacity", "",
            "| Per month | Conservative | Expected | Optimistic |", "|---|---|---|---|",
            line(f"Released hours at {currency} {_plain(rate)}", lambda r: _money(r["grossMonthly"], currency)),
            line("Less operating cost", lambda r: _money(-operating, currency)),
            line("**Net value**", lambda r: f"**{_money(r['netMonthly'], currency)}**"),
            line("**Net value per year**", lambda r: f"**{_money(r['netAnnual'], currency)}**"),
        ]
    else:
        out += [
            "### What the released hours could be worth", "",
            "The client has not given the loaded cost of an hour, so no saving is quoted. The rates "
            "below are illustrative, not a statement about this client: find the one that matches.", "",
            "| If one hour costs | Conservative | Expected | Optimistic |", "|---|---|---|---|",
            *(
                line(f"{currency} {r8}", lambda r, r8=r8: _money(_round(r["hoursReleased"] * r8, 0) - operating, currency))
                for r8 in ILLUSTRATIVE_RATES
            ),
            "", f"Net per month, after {_money(operating, currency)} of operating cost.",
        ]
    if expected["hoursReleased"] > 0:
        out += ["", f"In the expected case the running cost is covered from "
                f"{currency} {_plain(_round(operating / expected['hoursReleased'], 2))} per hour upwards."]

    # One input at a time, across its own conservative-to-optimistic range.
    share_e, auto_e, exc_e = raw["expected"]
    sweeps = []
    for label, i in (("Share handled without a person", 0), ("Human time on those items", 1), ("Human time on exceptions", 2)):
        ends = []
        for name in ("conservative", "optimistic"):
            values = [share_e, auto_e, exc_e]
            values[i] = raw[name][i]
            ends.append(_round(baseline - _round(_hours_after(volume, *values))))
        sweeps.append((label, ends[0], ends[1], _round(abs(ends[1] - ends[0]))))
    # An input held the same in every scenario moves nothing; keep one row at least.
    sweeps = sorted(sweeps, key=lambda s: -s[3])
    sweeps = [s for s in sweeps if s[3]] or sweeps[:1]
    out += [
        "", "### Sensitivity of the expected case", "",
        "| Input moved alone, conservative to optimistic | Hours released | Swing |", "|---|---|---|",
        *(f"| {label} | {_h(a)} to {_h(b)} | {_h(swing)} h |" for label, a, b, swing in sweeps),
    ]

    # A case that beats what the client asked for needs evidence, not applause.
    above_target = False
    if isinstance(inputs.get("targetReductionPct"), dict):
        target, stated, note = _sourced(
            inputs["targetReductionPct"], "targetReductionPct", source_text, high=100
        )
        above_target = stated and expected["reductionPct"] > target
        if above_target:
            out += ["", f"**The expected case ({_plain(expected['reductionPct'])}%) is above the "
                    f"client's own target of {_plain(target)}%** (“{_cell(note)}”). Treat the "
                    "difference as unproven until the proof of concept measures it."]

    out += ["", "Released hours are capacity. They become a saving only if headcount changes or the "
            "hours move to other work, and that is the client's decision. All figures are Estimated, "
            "calculated from the inputs above."]

    headline = (
        f"{_h(expected['hoursReleased'])} hours released per month in the expected case "
        f"({_plain(expected['reductionPct'])}% of {_h(baseline)})"
    )
    if rate is not None:
        headline += (f", worth {_money(expected['netMonthly'], currency)} per month net of operating "
                     f"cost at {currency} {_plain(rate)} per hour")
    else:
        headline += "; the money value depends on a labour cost the client has not provided"

    return Calculation(
        kind="roi", inputs=inputs,
        results={
            "baselineHours": baseline, "operatingCostMonthly": operating, "hourlyRate": rate,
            "currency": currency, "scenarios": results, "mostSensitiveInput": sweeps[0][0],
            "aboveClientTarget": above_target,
            "clientStated": {"volumePerMonth": volume_stated, "minutesPerItem": minutes_stated},
        },
        markdown="\n".join(out),
        tokens={
            "roi.headline": headline, "roi.baseline_hours": _h(baseline),
            "roi.expected_hours": _h(expected["hoursReleased"]),
            "roi.expected_reduction": f"{_plain(expected['reductionPct'])}%",
            "roi.most_sensitive": sweeps[0][0].lower(),
        },
    )


# --- applying a calculation to an artifact --------------------------------


def _block(kind: str) -> re.Pattern[str]:
    return re.compile(rf"```(?:json\s+)?fde-{kind}[^\n]*\n(.*?)\n\s*```", re.DOTALL)


def calculate(
    kind: str, artifact: str, assumptions: Assumptions, source_text: str
) -> Calculation:
    """Read the artifact's input block and calculate it, or say what is wrong."""
    match = _block(kind).search(artifact)
    if match is None:
        raise CalcInputError(f"The artifact has no ```json fde-{kind}``` block.")
    try:
        inputs = json.loads(match.group(1))
    except json.JSONDecodeError as err:
        raise CalcInputError(f"The fde-{kind} block is not valid JSON: {err}.") from err
    inputs = _object(inputs, "The block")
    if kind == "estimate":
        return calculate_estimate(inputs, assumptions)
    return calculate_roi(inputs, assumptions, source_text)


def apply(artifact: str, calculation: Calculation) -> str:
    """Put the calculated tables where the block was and fill in {{tokens}}."""
    pattern = _block(calculation.kind)
    if pattern.search(artifact):
        artifact = pattern.sub(lambda _: calculation.markdown, artifact, count=1)
        artifact = pattern.sub("", artifact)
    else:  # the block had to be asked for separately
        artifact = f"{artifact.rstrip()}\n\n## Calculated figures\n\n{calculation.markdown}\n"
    # A name that does not exist points the reader at the table instead of
    # printing braces in a client deliverable.
    return _TOKEN.sub(
        lambda m: calculation.tokens.get(m.group(1), "the calculated figure in the table"), artifact
    )
