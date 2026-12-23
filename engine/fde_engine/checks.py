"""Checks a finished report without calling a model.

Each check looks for a defect a stored report actually had: a total that is not
the sum of its rows, a labour rate nobody gave, a production result for a system
that is not in production. They read text the agents wrote, so each one is
narrow on purpose. A check that cries wolf is one people stop reading, and what
it cannot parse it leaves alone rather than guesses at.

Free and repeatable, so they are computed on request and never stored: a new
check applies to every report ever written.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import asdict, dataclass

from .calc import ILLUSTRATIVE_RATES

#: What each check establishes, in the words the engagement page shows.
CHECKS = {
    "complete": "Every section is finished",
    "placeholders": "No unfilled placeholders",
    "totals": "Totals equal the sum of their rows",
    "pert": "PERT values follow from their estimates",
    "hourly-rate": "No hourly rate without a source",
    "savings": "No saving quoted without an hourly cost",
    "figures": "Later sections quote the calculated figures",
    "measurements": "No production results before go-live",
}

_NUM = r"\d[\d,]*(?:\.\d+)?"
_CELL = re.compile(rf"^[~≈]?\s*(\(?[-−+]?\s*\(?)(\$|USD |EUR |GBP |BRL )?\s?({_NUM})\)?\s*(.*)$")
_MONEY = rf"(?:\$|USD|EUR|GBP|BRL|AED)\s?({_NUM})"
_HOURLY = re.compile(rf"{_MONEY}\s?(?:/\s?(?:h|hr|hour)\b|(?:per|an) hour\b)", re.IGNORECASE)
_SAVING = re.compile(
    r"\b(?:net (?:annual |monthly |realized )?(?:benefit|value|saving)s?|cost savings?"
    r"|annual savings?|monthly savings?|payback|ROI multiple)\b",
    re.IGNORECASE,
)
_NO_SAVING = re.compile(r"\b(?:no|not|never|without|cannot|illustrative)\b", re.IGNORECASE)
_RELEASED = re.compile(rf"({_NUM})\s(?:staff |monthly |analyst )?hours released", re.IGNORECASE)
_REDUCTION = re.compile(rf"({_NUM})% reduction\b", re.IGNORECASE)
#: What a cloud alert costs per hour is not what a person does.
_CLOUD_SPEND = re.compile(r"spend|billing|run-rate|exceeds|baseline: ~", re.IGNORECASE)
_TOTAL_ROW = re.compile(r"^(?:grand |phase |workstream \d+ |p\d+ )?total\b", re.IGNORECASE)
_MEASURED = re.compile(r"\b(?:realized|realised|observed)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Finding:
    check: str
    section: str
    detail: str
    excerpt: str = ""


def _value(text: str) -> float:
    return float(text.replace(",", ""))


def _clean(cell: str) -> str:
    return cell.replace("**", "").replace("$O$", "O").replace("$M$", "M").strip()


def _tables(markdown: str) -> Iterator[tuple[list[str], list[list[str]]]]:
    """Header and body rows of every well-formed table outside code fences."""
    block: list[list[str]] = []
    fenced = False
    for line in [*markdown.splitlines(), ""]:
        if line.strip().startswith("```"):
            fenced = not fenced
        elif not fenced and line.strip().startswith("|"):
            cells = re.split(r"(?<!\\)\|", line.strip().strip("|"))
            block.append([_clean(c) for c in cells])
            continue
        if len(block) > 2 and all(re.fullmatch(r":?-+:?", c) for c in block[1]):
            width = len(block[0])
            yield block[0], [r for r in block[2:] if len(r) == width]
        block = []


def _amount(cell: str) -> tuple[float, str] | None:
    """The number a cell holds and what it counts, or None if it is not just that."""
    m = _CELL.match(cell)
    if not m or re.match(r"(?:to|[-–—/×x*])\s?\d", m.group(4)):
        return None
    sign = -1 if re.search(r"[-−(]", m.group(1)) else 1
    unit = re.sub(r"[^a-z/%$]", "", ((m.group(2) or "") + m.group(4)).lower())
    return sign * _value(m.group(3)), unit


def _incomplete(section: str, text: str) -> Iterator[Finding]:
    body = text.rstrip()
    if body.count("```") % 2:
        yield Finding("complete", section, "A code block is never closed.", body[-120:])
    elif not body or not re.search(r"[.!?|:;)\]`*_\"”’>]$", body):
        yield Finding("complete", section, "The text stops mid-sentence.", body[-120:])


def _placeholders(section: str, text: str) -> Iterator[Finding]:
    for m in re.finditer(r"\{\{\s*(?:estimate|roi)\.[^}]*\}\}|```json fde-\w+|the calculated figure in", text):
        yield Finding("placeholders", section, "A calculated figure was never filled in.", m.group())


def _totals(section: str, text: str) -> Iterator[Finding]:
    for header, rows in _tables(text):
        if len(rows) < 3 or not _TOTAL_ROW.match(rows[-1][0]):
            continue
        for col in range(1, len(header)):
            # Deviations do not add up, and parallel or rounded weeks need not.
            if re.search(r"std|deviation|week|duration", header[col], re.IGNORECASE):
                continue
            cells = [_amount(r[col]) for r in rows]
            if any(c is None for c in cells) or len({c[1] for c in cells}) > 1:
                continue
            *parts, total = [c[0] for c in cells]
            if abs(sum(parts) - total) > 0.05 * len(parts) + 0.051:
                yield Finding(
                    "totals", section,
                    f"{header[col]}: the rows add up to {sum(parts):,.1f}, the total says {total:,.1f}.",
                    " | ".join(rows[-1]),
                )


def _pert(section: str, text: str) -> Iterator[Finding]:
    for header, rows in _tables(text):
        def column(pattern: str) -> int | None:
            return next((i for i, h in enumerate(header) if re.search(pattern, h, re.IGNORECASE)), None)

        cols = [column(p) for p in ("optimistic", "most likely", "pessimistic", r"\bpert\b")]
        if None in cols:
            continue
        for row in rows:
            cells = [_amount(row[c]) for c in cols]
            if _TOTAL_ROW.match(row[0]) or any(c is None for c in cells):
                continue
            o, m, p, e = (c[0] for c in cells)
            right = (o + 4 * m + p) / 6
            if abs(right - e) > 0.51:  # tables rounded to whole hours are fine
                yield Finding("pert", section, f"Should be {right:.1f} h, printed as {e:g} h.", " | ".join(row)[:160])


def _hourly_rates(section: str, text: str, allowed: set[float]) -> Iterator[Finding]:
    found: dict[float, list[re.Match[str]]] = {}
    for m in _HOURLY.finditer(text):
        before = text[max(0, m.start() - 60) : m.start()]
        if _value(m.group(1)) not in allowed | {0.0} and not _CLOUD_SPEND.search(before):
            found.setdefault(_value(m.group(1)), []).append(m)
    for rate, uses in found.items():  # one finding per rate, however often it is used
        times = "once" if len(uses) == 1 else f"{len(uses)} times"
        yield Finding(
            "hourly-rate", section,
            f"{rate:g} an hour is used {times}; neither the client nor the engagement team gave it.",
            _around(text, uses[0]),
        )


def _savings(section: str, text: str, running_cost: float | None) -> Iterator[Finding]:
    lines = [
        line.strip()
        for line in text.splitlines()
        if _SAVING.search(line)
        and not _NO_SAVING.search(line)
        # Below that it is a unit cost, not a saving; nor is what the system
        # costs to run, which the engine calculated and a report may cite.
        and any(_value(n) >= 1000 and _value(n) != running_cost for n in re.findall(_MONEY, line))
    ]
    if lines:
        yield Finding(
            "savings", section,
            f"{len(lines)} line{'s' * (len(lines) > 1)} put money on the benefit; the client's hourly cost is not known.",
            lines[0][:200],
        )


def _figures(section: str, text: str, roi: Mapping, client_numbers: set[float]) -> Iterator[Finding]:
    scenarios = roi["scenarios"].values()
    hours = {s["hoursReleased"] for s in scenarios}
    hours |= {round(roi["baselineHours"] * pct / 100, 1) for pct in client_numbers if pct <= 100}
    shares = {s["reductionPct"] for s in scenarios} | client_numbers
    for pattern, allowed in ((_RELEASED, hours), (_REDUCTION, shares)):
        for m in pattern.finditer(text):
            if not any(abs(_value(m.group(1)) - a) < 0.051 for a in allowed):
                yield Finding("figures", section, f"{m.group(1)} is not one of the calculated figures.", _around(text, m))


def _measurements(section: str, text: str) -> Iterator[Finding]:
    for header, rows in _tables(text):
        for col, name in enumerate(header):
            if col and _MEASURED.search(name) and not re.search(r"variance|source|basis|how|method", name, re.IGNORECASE):
                invented = [r for r in rows if _amount(r[col])]
                if invented:
                    yield Finding(
                        "measurements", section,
                        f"“{name}” holds {len(invented)} results for a system that is not live.",
                        " | ".join(invented[0])[:160],
                    )


def _around(text: str, m: re.Match[str]) -> str:
    return " ".join(text[max(0, m.start() - 60) : m.end() + 40].split())


def check_report(
    sections: Mapping[str, str],
    *,
    client_text: str,
    hourly_rate: float | None = None,
    roi: Mapping | None = None,
) -> list[Finding]:
    """Every defect found, in section order. `roi` is the stored calculation."""
    client_numbers = {_value(n) for n in re.findall(_NUM, client_text)}
    # Only a rate the client wrote as one: their "35 invoices" is not $35 an hour.
    allowed = {_value(m.group(1)) for m in _HOURLY.finditer(client_text)}
    allowed |= {float(r) for r in ILLUSTRATIVE_RATES}
    if hourly_rate is not None:
        allowed.add(hourly_rate)
    if roi:
        if roi.get("hourlyRate") is not None:
            hourly_rate = roi["hourlyRate"]
            allowed.add(hourly_rate)
        released = roi["scenarios"]["expected"]["hoursReleased"]
        if released > 0:  # the break-even rate the engine prints
            allowed.add(round(roi["operatingCostMonthly"] / released, 2))

    findings: list[Finding] = []
    for section, text in sections.items():
        findings += _incomplete(section, text)
        findings += _placeholders(section, text)
        findings += _totals(section, text)
        findings += _pert(section, text)
        findings += _hourly_rates(section, text, allowed)
        findings += _measurements(section, text)
        if hourly_rate is None and not _HOURLY.search(client_text):
            findings += _savings(section, text, roi and roi.get("operatingCostMonthly"))
        if roi:
            findings += _figures(section, text, roi, client_numbers)
    return list(dict.fromkeys(findings))


def _readable(excerpt: str) -> str:
    """An excerpt without the markdown it was cut from."""
    text = re.sub(r"\*\*|`|<br\s*/?>", " ", excerpt)
    text = re.sub(r"\|(?:[\s:|-]*\|)?", " · ", text)
    return re.sub(r"\s+", " ", re.sub(r"(?:\s*·\s*)+", " · ", text)).strip(" ·:-")


def as_payload(findings: list[Finding], *, has_roi: bool) -> dict:
    """What the CLI prints: every check with its result, not only the failures."""
    return {
        "checks": [
            {
                "key": key,
                "label": label,
                # Nothing calculated to compare against is not a pass.
                "applies": has_roi or key != "figures",
                "findings": [{**asdict(f), "excerpt": _readable(f.excerpt)} for f in findings if f.check == key],
            }
            for key, label in CHECKS.items()
        ],
        "total": len(findings),
    }
