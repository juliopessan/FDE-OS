"""Hours each role is needed, week by week, over every scheduled engagement.

Demand comes from the stored estimates, so nothing here calls a model. Phases
follow one another. Inside a phase the roles work in parallel, one person each,
so the busiest role sets its length and every role's hours spread evenly over
it. That is the "one person per role" schedule the report prints.

Planned by role, not by person: it says "integration is 12 hours short in
March", and who fills them is decided elsewhere.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import date, timedelta

from .calc import ROLES

#: Below this a difference is rounding, not a shortage.
_TOLERANCE = 0.05


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def spread(estimate: Mapping, start: date) -> dict[date, dict[str, float]]:
    """One engagement's buffered hours per role, keyed by the week's Monday."""
    weekly = estimate["weeklyHours"]
    factor = 1 + estimate["bufferPct"] / 100
    first = _monday(start)
    # In working weeks from that Monday: a Wednesday start is 0.4 of a week in.
    cursor = min(start.weekday(), 5) / 5
    demand: dict[date, dict[str, float]] = {}
    for phase in estimate["phases"]:
        hours = {role: h * factor for role, h in phase["hoursByRole"].items() if h > 0}
        if not hours:
            continue
        length = max(hours.values()) / weekly
        end = cursor + length
        for week in range(math.floor(cursor), math.ceil(end)):
            share = (min(end, week + 1) - max(cursor, week)) / length
            if share <= 1e-9:
                continue
            bucket = demand.setdefault(first + timedelta(weeks=week), dict.fromkeys(ROLES, 0.0))
            for role, h in hours.items():
                bucket[role] += h * share
        cursor = end
    return demand


def plan(
    engagements: Sequence[Mapping], capacity: Mapping[str, float], today: date
) -> dict:
    """Demand against capacity from this week on.

    Each engagement is `{id, name, startDate, estimate}`; without a start date
    or an estimate it is listed and left out of the sums. A role with no
    capacity set shows its demand and is never called short.
    """
    this_week = _monday(today)
    weeks: dict[date, dict[str, dict[str, float]]] = {}
    listed = []
    for e in engagements:
        row = {
            "id": e["id"], "name": e["name"], "startDate": e["startDate"],
            "hasEstimate": e["estimate"] is not None, "endWeek": None, "remainingHours": None,
        }
        if e["startDate"] and e["estimate"]:
            demand = spread(e["estimate"], date.fromisoformat(e["startDate"]))
            ahead = {w: roles for w, roles in demand.items() if w >= this_week}
            row["endWeek"] = max(demand).isoformat() if demand else None
            row["remainingHours"] = round(sum(sum(r.values()) for r in ahead.values()), 1)
            for week, roles in ahead.items():
                for role, h in roles.items():
                    if h > 0:
                        # By id: two engagements may be for the same client.
                        weeks.setdefault(week, {}).setdefault(role, {})[e["id"]] = h
        listed.append(row)

    names = {e["id"]: e["name"] for e in engagements}
    table = []
    if weeks:
        week = min(weeks)
        while week <= max(weeks):
            cells = {}
            for role in ROLES:
                by = weeks.get(week, {}).get(role, {})
                hours, available = sum(by.values()), capacity.get(role)
                short = 0.0 if available is None else max(0.0, hours - available)
                cells[role] = {
                    "hours": round(hours, 1),
                    "short": round(short, 1) if short > _TOLERANCE else 0.0,
                    "by": [{"name": names[i], "hours": round(h, 1)} for i, h in by.items()],
                }
            table.append({"week": week.isoformat(), "roles": cells})
            week += timedelta(weeks=1)

    roles = []
    for role, label in ROLES.items():
        cells = [(w["week"], w["roles"][role]) for w in table]
        peak = max(cells, key=lambda c: c[1]["hours"], default=None)
        short = [(w, c) for w, c in cells if c["short"]]
        roles.append({
            "key": role, "label": label, "capacity": capacity.get(role),
            "peakHours": peak[1]["hours"] if peak else 0.0,
            "peakWeek": peak[0] if peak and peak[1]["hours"] else None,
            "shortWeeks": len(short),
            "firstShortWeek": short[0][0] if short else None,
            "maxShort": max((c["short"] for _, c in short), default=0.0),
        })
    return {"weeks": table, "roles": roles, "engagements": listed}
