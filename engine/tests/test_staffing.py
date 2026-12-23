"""Demand by role and week: hours are conserved, placed right, and compared."""

from __future__ import annotations

from datetime import date

import pytest
from test_pipeline import ENGAGEMENT, conn, model  # noqa: F401 — fixtures

from fde_engine import pipeline
from fde_engine.staffing import plan, spread

MONDAY = date(2027, 1, 4)


def estimate(*phases: dict[str, float], weekly=25.0, buffer=0.0) -> dict:
    return {"weeklyHours": weekly, "bufferPct": buffer, "phases": [{"hoursByRole": p} for p in phases]}


def engagement(id="a", start="2027-01-04", est=None, name=None) -> dict:
    return {"id": id, "name": name or id, "startDate": start, "estimate": est}


def hours(result: dict, role: str) -> list[float]:
    return [w["roles"][role]["hours"] for w in result["weeks"]]


def test_the_busiest_role_sets_the_length_and_the_others_spread_over_it():
    demand = spread(estimate({"fde": 50, "data": 10}), MONDAY)
    assert [d["fde"] for d in demand.values()] == [25, 25]
    assert [d["data"] for d in demand.values()] == [5, 5]


def test_the_buffer_is_staffed_too():
    assert sum(d["fde"] for d in spread(estimate({"fde": 100}, buffer=20), MONDAY).values()) == pytest.approx(120)


@pytest.mark.parametrize("start", [date(2027, 1, d) for d in range(4, 11)])
def test_no_hour_is_lost_or_added_whatever_the_weekday(start):
    est = estimate({"fde": 44.8, "integration": 14.3}, {"fde": 49.5, "data": 25.0}, {"security": 32.0})
    demand = spread(est, start)
    for role, total in {"fde": 94.3, "integration": 14.3, "data": 25.0, "security": 32.0}.items():
        assert sum(d[role] for d in demand.values()) == pytest.approx(total)
    assert max(d["fde"] for d in demand.values()) <= 25 + 1e-9


def test_phases_follow_one_another_inside_a_week():
    demand = spread(estimate({"fde": 12.5}, {"data": 12.5}), MONDAY)
    assert demand == {MONDAY: {"fde": 12.5, "integration": 0, "data": 12.5, "security": 0}}


def test_a_midweek_start_leaves_less_of_the_first_week():
    demand = spread(estimate({"fde": 25}), date(2027, 1, 6))  # Wednesday
    assert [round(d["fde"], 6) for d in demand.values()] == [15, 10]


def test_a_weekend_start_begins_the_next_monday():
    assert list(spread(estimate({"fde": 25}), date(2027, 1, 9))) == [date(2027, 1, 11)]


def test_two_engagements_add_up_and_the_shortage_is_named():
    est = estimate({"fde": 50})
    # Same client twice: both count.
    result = plan([engagement("a", est=est, name="X"), engagement("b", "2027-01-11", est, "X")], {"fde": 30}, MONDAY)
    assert hours(result, "fde") == [25, 50, 25]
    assert [w["roles"]["fde"]["short"] for w in result["weeks"]] == [0, 20, 0]
    assert result["weeks"][1]["roles"]["fde"]["by"] == [{"name": "X", "hours": 25.0}] * 2
    fde = result["roles"][0]
    assert (fde["shortWeeks"], fde["firstShortWeek"], fde["maxShort"]) == (1, "2027-01-11", 20.0)


def test_a_role_without_capacity_is_not_called_short_but_zero_capacity_is():
    est = estimate({"fde": 25, "data": 10})
    result = plan([engagement(est=est)], {"data": 0}, MONDAY)
    assert result["weeks"][0]["roles"]["fde"]["short"] == 0
    assert result["roles"][0]["capacity"] is None
    assert result["weeks"][0]["roles"]["data"]["short"] == 10


def test_past_weeks_are_dropped():
    result = plan([engagement(est=estimate({"fde": 75}))], {}, date(2027, 1, 13))
    assert [w["week"] for w in result["weeks"]] == ["2027-01-11", "2027-01-18"]
    assert result["engagements"][0]["remainingHours"] == 50


def test_unscheduled_and_unestimated_engagements_are_listed_not_summed():
    result = plan([engagement("a", None, estimate({"fde": 25})), engagement("b")], {"fde": 1}, MONDAY)
    assert result["weeks"] == []
    assert [(e["id"], e["hasEstimate"]) for e in result["engagements"]] == [("a", True), ("b", False)]


def test_the_plan_reads_the_stored_estimate(conn, model):
    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)
    conn.execute("UPDATE engagements SET start_date = '2027-01-04'")
    conn.execute("INSERT INTO role_capacity VALUES ('fde', 5)")
    result = pipeline.staffing_plan(conn, today=MONDAY)
    assert hours(result, "fde") == [9.6]  # 8 h expected, 20% buffer
    assert result["roles"][0]["maxShort"] == 4.6
