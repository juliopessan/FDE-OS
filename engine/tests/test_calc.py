"""The report's arithmetic, checked by hand against real engagement inputs."""

from __future__ import annotations

import copy
import json

import pytest

from fde_engine import calc
from fde_engine.calc import Assumptions, CalcInputError

CLIENT = """We process approximately 12,000 invoices per month, with an average handling
time of 14 minutes. The goal is to reduce manual effort by 60-70%."""

ROI = {
    "unit": "invoices",
    "volumePerMonth": {"value": 12000, "quote": "approximately 12,000 invoices per month"},
    "minutesPerItem": {"value": 14, "quote": "average handling time of 14 minutes"},
    "hourlyRate": None,
    "currency": "USD",
    "targetReductionPct": {"value": 70, "quote": "reduce manual effort by 60-70%"},
    "costPerItem": 0.06,
    "fixedMonthlyCost": 1800,
    "scenarios": {
        "conservative": {"autonomousShare": 0.40, "minutesPerAutonomousItem": 0.2, "minutesPerException": 6},
        "expected": {"autonomousShare": 0.65, "minutesPerAutonomousItem": 0.2, "minutesPerException": 4},
        "optimistic": {"autonomousShare": 0.80, "minutesPerAutonomousItem": 0.2, "minutesPerException": 2.5},
    },
}


def task(o, m, p, role="fde", name="T"):
    return {"task": name, "role": role, "optimistic": o, "mostLikely": m, "pessimistic": p}


def estimate(*tasks, **assumptions):
    return calc.calculate_estimate(
        {"phases": [{"name": "Build", "tasks": list(tasks)}]}, Assumptions(**assumptions)
    )


def roi(assumptions=Assumptions(), client=CLIENT, **changes):
    return calc.calculate_roi({**copy.deepcopy(ROI), **changes}, assumptions, client)


# --- effort ---------------------------------------------------------------


@pytest.mark.parametrize("o,m,p,expected", [
    # Triples from stored reports, with what the model wrote: 40.7, 6.8 and 7.8.
    (24, 40, 64, 41.3), (3, 6, 12, 6.5), (3, 7, 14, 7.5),
    (8, 12, 22, 13.0),
])
def test_pert_is_right_where_the_model_was_not(o, m, p, expected):
    assert estimate(task(o, m, p)).results["totalExpectedHours"] == expected


def test_totals_add_up_as_printed():
    # Each is 9.333…: the column prints 9.3 three times, so it must total 27.9.
    c = estimate(*[task(6, 9, 14)] * 3)
    assert c.results["totalExpectedHours"] == 27.9
    assert "**27.9**" in c.markdown


def test_buffer_weeks_and_spread():
    c = estimate(task(10, 16, 40), task(10, 16, 40), weekly_hours=25, buffer_pct=20)
    phase = c.results["phases"][0]
    assert phase["expectedHours"] == 38.0
    assert phase["bufferedHours"] == 45.6
    assert phase["soloWeeks"] == 1.8
    # Independent tasks: sqrt(5² + 5²), not 5 + 5.
    assert phase["standardDeviation"] == 7.1


def test_a_long_phase_needs_reinforcement_and_roles_shorten_it():
    tasks = [task(12, 12, 12, "fde")] * 4 + [task(12, 12, 12, "integration")] * 4
    c = estimate(*tasks, weekly_hours=25, buffer_pct=0)
    assert c.results["soloWeeks"] == 3.8 and c.results["teamWeeks"] == 1.9
    assert "Reinforcement is required in Build" in c.results["verdict"]
    assert c.results["hoursByRole"] == {"fde": 48.0, "integration": 48.0}


def test_oversized_tasks_are_named():
    assert "to break down before committing: Everything" in estimate(task(20, 40, 60, name="Everything")).markdown


@pytest.mark.parametrize("bad", [
    task(8, 4, 12), task(0, 0, 0), task(1, 2, 3, role="wizard"), task("4", 8, 12),
    task(True, 8, 12), task(1, 2, float("nan")), task(-1, 2, 3), task(1, 2, 3, name=" "),
])
def test_impossible_estimates_are_rejected(bad):
    with pytest.raises(CalcInputError):
        estimate(bad)


# --- ROI ------------------------------------------------------------------


def test_released_hours_count_the_human_time_on_automated_items():
    # A stored report claimed 2,520.0 here: it forgot 0.2 min on 7,800 invoices.
    c = roi()
    assert c.results["baselineHours"] == 2800.0
    assert c.results["scenarios"]["expected"]["hoursReleased"] == 2494.0


def test_without_a_rate_there_is_no_saving_only_illustrative_rows():
    c = roi()
    assert c.results["hourlyRate"] is None
    assert "netAnnual" not in c.results["scenarios"]["expected"]
    assert "Net value per year" not in c.markdown
    assert "| USD 30 |" in c.markdown and "illustrative" in c.markdown
    assert "not provided" in c.tokens["roi.headline"]


def test_a_rate_the_agent_invented_is_ignored():
    for claim in (
        {"value": 30, "basis": "market benchmark"},
        {"value": 30, "quote": "analysts cost $30 per hour"},      # never said
        {"value": 14, "quote": "average handling time of 14 minutes"},  # not a rate
    ):
        assert roi(hourlyRate=claim).results["hourlyRate"] is None


def test_a_rate_the_client_stated_is_used():
    c = roi(client=CLIENT + " Each analyst costs EUR 32 per hour, loaded.", currency="EUR",
            hourlyRate={"value": 32, "quote": "Each analyst costs EUR 32 per hour"})
    e = c.results["scenarios"]["expected"]
    assert (c.results["currency"], e["grossMonthly"], e["netMonthly"]) == ("EUR", 79808, 77288)
    assert e["netAnnual"] == 77288 * 12


def test_the_operators_rate_wins():
    c = roi(Assumptions(hourly_rate=40, currency="GBP"), client=CLIENT + " costs USD 32 per hour",
            hourlyRate={"value": 32, "quote": "costs USD 32 per hour"})
    assert (c.results["hourlyRate"], c.results["currency"]) == (40, "GBP")


def test_inputs_say_whether_the_client_stated_them():
    c = roi(minutesPerItem={"value": 14, "quote": "about fourteen, 14, they think"})
    assert "Client stated: “approximately 12,000 invoices per month”" in c.markdown
    assert c.results["clientStated"] == {"volumePerMonth": True, "minutesPerItem": False}


def test_a_case_above_the_clients_target_is_called_out():
    assert roi().results["aboveClientTarget"] is True
    assert "above the client's own target of 70%" in roi().markdown
    assert roi(targetReductionPct={"value": 95, "quote": "x"}).results["aboveClientTarget"] is False


def test_sensitivity_moves_one_input_at_a_time():
    c = roi()
    assert c.results["mostSensitiveInput"] == "Share handled without a person"
    # 4 min per exception, share at 40% and 80%: 2,800 − 496 and 2,800 − 192.
    assert "| 2,304.0 to 2,608.0 | 304.0 h |" in c.markdown
    # Expected share, exceptions at 6 and 2.5 min: 2,800 − 446 and 2,800 − 201.
    assert "| 2,354.0 to 2,599.0 | 245.0 h |" in c.markdown
    # Held at 0.2 min throughout, so it has no sensitivity to report.
    assert "0.0 h |" not in c.markdown


def test_scenarios_in_the_wrong_order_are_rejected():
    s = copy.deepcopy(ROI["scenarios"])
    s["conservative"], s["optimistic"] = s["optimistic"], s["conservative"]
    with pytest.raises(CalcInputError, match="from conservative"):
        roi(scenarios=s)


@pytest.mark.parametrize("change", [
    {"volumePerMonth": None}, {"volumePerMonth": {"value": 0}}, {"costPerItem": -1},
    {"scenarios": {}}, {"scenarios": {**ROI["scenarios"], "expected": {"autonomousShare": 65}}},
])
def test_impossible_roi_inputs_are_rejected(change):
    with pytest.raises(CalcInputError):
        roi(**change)


@pytest.mark.parametrize("value,quote,ok", [
    (12000, "12.000 notas por mês", True), (12000, "12,000 a month", True),
    (12.5, "12,5 minutos", True), (12, "12,000 a month", False), (60, "60-70%", True),
    (0.08, "$0.08 each", True), (1234567.5, "1.234.567,5", True), (12000.5, "12,000.5", True),
])
def test_written_numbers_are_read_in_both_conventions(value, quote, ok):
    assert calc.is_quoted(value, quote, f"They said {quote}, roughly.") is ok


# --- applying it to an artifact -------------------------------------------


def test_the_block_becomes_tables_and_tokens_become_figures():
    artifact = (
        "# ROI\n\nWe expect {{roi.headline}}. Saves {{roi.made_up}}.\n\n"
        f"```json fde-roi\n{json.dumps(ROI)}\n```\n\nAfter."
    )
    c = calc.calculate("roi", artifact, Assumptions(), CLIENT)
    out = calc.apply(artifact, c)
    assert "```" not in out and "{{" not in out
    assert "We expect 2,494.0 hours released per month" in out
    assert out.rstrip().endswith("After.")


def test_agent_text_cannot_break_out_of_a_table_cell():
    c = estimate({**task(1, 2, 3, name="a | b <script>"), "basis": "x\ny"})
    assert "a &#124; b &lt;script&gt;" in c.markdown and "| x y |" in c.markdown


@pytest.mark.parametrize("artifact", ["no block", "```json fde-roi\n{oops\n```", "```json fde-roi\n[1]\n```"])
def test_an_unreadable_block_says_why(artifact):
    with pytest.raises(CalcInputError):
        calc.calculate("roi", artifact, Assumptions(), CLIENT)


def test_the_prompts_example_cannot_be_copied_as_an_answer():
    from pathlib import Path

    import fde_engine

    prompt = (Path(fde_engine.__file__).parent / "prompts" / "_inputs_roi.md").read_text("utf-8")
    with pytest.raises(CalcInputError, match="must be a number"):
        calc.calculate("roi", prompt, Assumptions(), "")
